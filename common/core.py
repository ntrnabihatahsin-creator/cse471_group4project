"""Shared base: the Flask app, the database, login check, form reading and page filters."""
import hashlib
import os
import time
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, abort, flash, g, has_app_context, has_request_context, redirect, render_template, request, session, url_for
from flask_compress import Compress
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFError, CSRFProtect, generate_csrf
from markupsafe import Markup
from werkzeug.middleware.proxy_fix import ProxyFix

load_dotenv()                      # reads the private .env file, if there is one
app = Flask(__name__)

# ---------------------------------------------------------------- settings
database = os.environ.get("DATABASE_URL", "").strip() or "sqlite:///reconcilex_v2.db"
if database.startswith("postgres"):            # Neon and Render give postgres:// or postgresql://
    database = "postgresql+psycopg://" + database.split("://", 1)[1]
ONLINE = database.startswith("postgresql")
secret = os.environ.get("SECRET_KEY")
if ONLINE and not secret:
    raise RuntimeError("Set SECRET_KEY before running with an online database.")

app.config.update(
    SECRET_KEY=secret or "local-development-only",
    SQLALCHEMY_DATABASE_URI=database,
    # Neon shares its connections, so a query remembered on one may be missing on the next: None turns remembering off
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "connect_args": {"prepare_threshold": None}} if ONLINE
    else {"connect_args": {"timeout": 60}},    # SQLite saves one at a time: wait while a sample shop is being made
    MAX_CONTENT_LENGTH=4 * 1024 * 1024,        # Vercel refuses more than 4.5 MB, so stop earlier with a clear message
    SEND_FILE_MAX_AGE_DEFAULT=7 * 24 * 3600,   # browsers keep CSS and fonts for a week
    SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("HTTPS") == "1",
    WTF_CSRF_TIME_LIMIT=None,
)
db = SQLAlchemy(app)
csrf = CSRFProtect(app)            # every form must carry a hidden token
Compress(app)                      # smaller pages, faster loading
if os.environ.get("HTTPS") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)


def add_missing_columns():
    """create_all() makes missing tables, but not a new column in a table that already exists.
    This adds those columns and gives old rows the usual starting value. It never deletes or changes anything else."""
    look, name = db.inspect(db.engine), db.engine.dialect.identifier_preparer.format_table
    there = {table.name: {column["name"] for column in look.get_columns(table.name)} for table in db.metadata.sorted_tables}
    for table in db.metadata.sorted_tables:
        for column in table.columns:
            if column.name not in there[table.name]:
                kind = column.type.compile(db.engine.dialect)
                db.session.execute(db.text(f"ALTER TABLE {name(table)} ADD COLUMN {column.name} {kind}"))
                if column.default is not None and column.default.is_scalar:
                    db.session.execute(table.update().values({column.name: column.default.arg}))
    db.session.commit()


# ---------------------------------------------------------------- time (Bangladesh, UTC+6)
DHAKA = timezone(timedelta(hours=6))


def now():
    if has_app_context() and "clock" in g:     # only demo.py sets this, to build past months
        return g.clock
    return datetime.now(DHAKA).replace(tzinfo=None, microsecond=0)


def today():
    return now().date()


# ---------------------------------------------------------------- login
IDLE = 2 * 3600                    # sign out after 2 hours without use


def pw_stamp(user):
    """Changes when the password changes, so old sign-ins and used reset links stop working."""
    return hashlib.sha256(user.pw.encode()).hexdigest()[:16]


def sign_in(user):
    session.clear()
    session.update(uid=user.id, pw=pw_stamp(user), seen=int(time.time()))


def signed_in():
    """The user of this browser, or None when nobody is signed in or it was unused for too long."""
    from common.models import User
    user = db.session.get(User, session.get("uid") or 0)
    if not user:
        return None
    if session.get("pw") != pw_stamp(user) or time.time() - session.get("seen", 0) > IDLE:
        session.clear()
        flash("Please sign in again. You are signed out after 2 hours without use, or when the password changes.", "warning")
        return None
    if user.paused:
        session.clear()
        flash("This shop is paused by the admin. Your records are safe. Please contact the person who runs this website.", "warning")
        return None
    if user.last_seen != today():                                  # saved once a day, for the admin page
        user.last_seen = today()
        db.session.commit()
    if time.time() - session["seen"] > 60:                         # once a minute is often enough
        session["seen"] = int(time.time())
    return user


def owner(view):
    """Only a signed-in shop owner may open the page."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = signed_in()
        if not user:
            return redirect(url_for("login"))
        if user.role != "owner":
            return redirect(url_for("admin"))
        g.user = user
        return view(*args, **kwargs)
    return wrapper


def q(model):
    """Rows of this shop only."""
    return model.query.filter_by(user_id=g.user.id)


def once(name, load):
    """While one page is shown, load the same records only once. Forms that save always load fresh ones."""
    if not has_request_context() or request.method != "GET":
        return load()
    kept = request.environ.setdefault("reconcilex.kept", {})
    if (g.user.id, name) not in kept:
        kept[g.user.id, name] = load()
    return kept[g.user.id, name]


def search_words():
    """What was typed in the search box, and the same for the database: % and _ are ordinary letters here."""
    text = request.args.get("search", "").strip()[:60]
    safe = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return text, f"%{safe}%"


def mine(model, row_id):
    """One row, or 404 when it belongs to another shop."""
    row = db.session.get(model, int(row_id)) if str(row_id).isdecimal() and len(str(row_id)) < 10 else None
    if not row or row.user_id != g.user.id:
        abort(404)
    return row


def audit(action, detail=""):
    from common.models import Audit
    db.session.add(Audit(user_id=g.user.id, action=action, detail=str(detail)[:250], at=now()))


# ---------------------------------------------------------------- reading forms safely
class BadInput(Exception):
    """Raised when a form value is wrong. The user sees the message and nothing is saved."""


def f(name, default="", limit=200):
    """Read text from the form."""
    value = request.form.get(name, default).strip()
    if len(value) > limit:
        raise BadInput(f"{name.replace('_', ' ').capitalize()} is too long (at most {limit} characters).")
    return value


def to_money(value, label="Amount", low=0.0, blank=0.0):
    value = str(value or "").replace(",", "").replace("৳", "").strip()
    if not value:
        if blank is None:
            raise BadInput(f"{label} is required.")
        return blank
    try:
        number = round(float(value), 2)
    except ValueError:
        raise BadInput(f"{label} must be a number.")
    if not abs(number) < 1_000_000_000:        # also refuses "nan" and "inf"
        raise BadInput(f"{label} is not a usable number.")
    if low is not None and number < low:
        raise BadInput(f"{label} cannot be less than {low:g}.")
    return number


def money(name, label=None, low=0.0, blank=0.0):
    return to_money(request.form.get(name), label or name.replace("_", " ").capitalize(), low, blank)


def to_whole(value, label="Quantity", low=0, blank=None):
    value = str(value or "").strip()
    if not value:
        if blank is None:
            raise BadInput(f"{label} is required.")
        return blank
    try:
        number = int(value)
    except ValueError:
        raise BadInput(f"{label} must be a whole number.")
    if abs(number) > 1_000_000:
        raise BadInput(f"{label} is too large.")
    if number < low:
        raise BadInput(f"{label} cannot be less than {low}.")
    return number


def whole(name, label=None, low=0, blank=None):
    return to_whole(request.form.get(name), label or name.capitalize(), low, blank)


def day(name, blank=None):
    value = request.form.get(name, "").strip()
    if not value:
        return blank
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise BadInput("Please choose a valid date.")


def month_bounds(text=None):
    """'2026-12' -> (1 Dec, 1 Jan). '2026' -> the whole year. Anything else -> this month."""
    text = text or ""
    try:
        if len(text) == 4:
            return date(int(text), 1, 1), date(int(text) + 1, 1, 1)
        start = date.fromisoformat(text + "-01")
        end = start + timedelta(days=32)
    except (ValueError, OverflowError):                             # not a month, or past the last date Python knows
        start = today().replace(day=1)
        end = start + timedelta(days=32)
    return start, end.replace(day=1)


def previous_month(start):
    year, month = (start.year - 1, 12) if start.month == 1 else (start.year, start.month - 1)
    return f"{year}-{month:02d}"


def back(default="dashboard"):
    """Return to the page the form was on (only if it is ours)."""
    came_from = request.referrer or ""
    return redirect(came_from if came_from.startswith(request.host_url) else url_for(default))


# ---------------------------------------------------------------- friendly errors
@app.errorhandler(BadInput)
def bad_input(error):
    db.session.rollback()
    if request.path.startswith("/api/"):
        return {"error": str(error)}, 400
    flash(str(error), "danger")
    return back()


@app.errorhandler(CSRFError)
def csrf_error(error):
    flash("The page was open too long. Please try again.", "warning")
    return back("login")


def error_page(code, title, text):
    if request.path.startswith("/api/"):
        return {"error": title}, code
    return render_template("error.html", code=code, title=title, text=text), code


@app.errorhandler(404)
def not_found(error):
    return error_page(404, "Page not found", "This record does not exist or belongs to another shop.")


@app.errorhandler(413)
def too_big(error):
    return error_page(413, "That file is too large", "Upload images of up to 4 MB in total. Send fewer at a time, or smaller ones.")


@app.errorhandler(500)
def broken(error):
    db.session.rollback()
    return error_page(500, "Something went wrong", "Nothing was saved. Go back and try again.")


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    # only this website's own files may run or load; a form may lead only here or to WhatsApp (the reminder button)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'self'; frame-ancestors 'self'; form-action 'self' https://wa.me https://*.whatsapp.com")
    if app.config["SESSION_COOKIE_SECURE"]:                        # online only: browsers then always use https
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


# ---------------------------------------------------------------- page filters
@app.template_filter("tk")
def tk(amount):
    amount = round(amount or 0, 2) + 0.0
    return ("-" if amount < 0 else "") + "৳{:,.2f}".format(abs(amount))


@app.template_filter("mask")
def mask(phone):
    if not phone or session.get("reveal"):
        return phone or ""
    return phone[:3] + "****" + phone[-3:] if len(phone) >= 8 else "****"


@app.template_filter("dt")
def dt(value):
    return value.strftime("%d %b %Y") if value else ""


@app.template_filter("month")
def month_name(text):
    """'2026-12' becomes 'December 2026'. A whole year, such as '2026', stays as it is."""
    return f"{month_bounds(text)[0]:%B %Y}" if len(text) == 7 else text


@app.template_filter("many")
def many(count, word):
    """(1, 'day') becomes '1 day'. (2, 'day') becomes '2 days'."""
    return f"{count} {word}{'' if count == 1 else 's'}"


def file_version(name):
    """Changes when the file changes, so browsers fetch the new one."""
    with open(os.path.join(app.static_folder, name), "rb") as file:
        return hashlib.md5(file.read()).hexdigest()[:8]


STYLE_VERSION = file_version("style.css") + file_version("app.js")


@app.template_global()
def csrf_field():
    """The hidden token inside every form."""
    return Markup('<input type="hidden" name="csrf_token" value="{}">').format(generate_csrf())


@app.context_processor
def page_values():
    return {"user": getattr(g, "user", None), "reveal": session.get("reveal"),
            "today": today(), "style_version": STYLE_VERSION}
