"""Shared workflow: register, sign in, sign out and the admin page."""
import os
import secrets
import time
from datetime import timedelta

from flask import abort, flash, g, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from common import sample_shops
from common.apis import ApiError, connected, send_email
from common.core import app, BadInput, db, f, now, ONLINE, owner, pw_stamp, sign_in, signed_in
from common.loader import is_on
from common.models import Audit, Order, Payment, User


FAILED = {}                                                       # {email: times of wrong passwords}
ASKED = {}                                                        # {email: times a reset link was sent}


def find_demo():
    """The demo shop, or None. It is made with the rules of several features, so it needs those to be merged."""
    if not is_on("demo"):
        return None
    from common import demo
    return demo.find_demo()


def too_many_tries(email):
    """At most 8 wrong passwords for one email in 15 minutes."""
    FAILED[email] = [t for t in FAILED.get(email, []) if time.time() - t < 900]
    return len(FAILED[email]) >= 8


@app.route("/")
def home():
    return redirect(url_for("dashboard" if session.get("uid") else "login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = f("email", limit=120).lower()
        if too_many_tries(email):
            raise BadInput("Too many wrong passwords. Wait 15 minutes.")
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first() or (sample_shops.first_sign_in(email, password) if is_on("demo") else None)
        if user and check_password_hash(user.pw, password):
            FAILED.pop(email, None)
            sign_in(user)
            return redirect(url_for("admin" if user.role == "admin" else "dashboard"))
        FAILED[email].append(time.time())
        flash("Email or password is incorrect.", "danger")
    return render_template("login.html", demo_shop=find_demo())


@app.route("/demo", methods=["POST"])
def demo_login():
    """Opens the shared demonstration shop without a password."""
    sign_in(find_demo() or abort(404))
    return redirect(url_for("dashboard"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = f("email", limit=120).lower()
        if "@" not in email:
            raise BadInput("Enter a valid email address.")
        if len(request.form.get("password", "")) < 8:
            raise BadInput("Use a password of at least 8 characters.")
        if email == admin_id():
            raise BadInput("Choose another email address.")
        if User.query.filter_by(email=email).first():
            raise BadInput("That email is already registered.")
        user = User(email=email, pw=generate_password_hash(request.form["password"]),
                    shop=f("shop", limit=80) or "My shop", notify_email=email, api_key=secrets.token_hex(24))
        db.session.add(user)
        db.session.commit()
        sign_in(user)
        flash("Welcome. Check these settings once, then add your first product.", "success")
        return redirect(url_for("settings_page"))
    return render_template("register.html")


def reset_links():
    """Signs a link, so nobody can make or change one without the website's secret key."""
    return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="reset-password")


def site_address():
    """From the settings, not from the browser: a faked address must never get into an email. Vercel and Render set their own."""
    vercel = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL")       # without https://, such as reconcilex.vercel.app
    return (os.environ.get("SITE_URL") or (vercel and "https://" + vercel) or os.environ.get("RENDER_EXTERNAL_URL")
            or "http://127.0.0.1:5001").rstrip("/")


@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "POST":
        email = f("email", limit=120).lower()
        if not (os.environ.get("BREVO_API_KEY") and os.environ.get("BREVO_SENDER")):
            raise BadInput("Email is not set up on this website, so no link can be sent. Ask the person who runs it.")
        ASKED[email] = [t for t in ASKED.get(email, []) if time.time() - t < 3600]
        user = User.query.filter_by(email=email, role="owner", is_demo=False).first()
        if user and len(ASKED[email]) < 3:                         # at most 3 emails an hour
            ASKED[email].append(time.time())
            link = site_address() + url_for("reset", token=reset_links().dumps([user.id, pw_stamp(user)]))
            try:
                send_email(user.email, "ReconcileX: choose a new password",
                           f"<p>Open this link to choose a new password. It works for 30 minutes, once.</p><p><a href='{link}'>{link}</a></p>"
                           "<p>You did not ask for this? Then ignore this email. Your password stays the same.</p>")
            except ApiError as error:
                app.logger.warning("reset email failed: %s", error)
        # the same answer for every address, so nobody can find out who has a shop here
        flash("If that address has a shop, a link is on its way. Look in the spam folder too.", "info")
        return redirect(url_for("login"))
    return render_template("forgot.html")


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset(token):
    try:
        user_id, stamp = reset_links().loads(token, max_age=1800)
    except BadSignature:                                           # changed by hand, or older than 30 minutes
        user_id, stamp = 0, ""
    user = db.session.get(User, user_id)
    if not user or stamp != pw_stamp(user):                        # the password already changed, so the link was used
        flash("This link is no longer valid. Ask for a new one.", "warning")
        return redirect(url_for("forgot"))
    if request.method == "POST":
        if len(request.form.get("password", "")) < 8:
            raise BadInput("Use a password of at least 8 characters.")
        user.pw = generate_password_hash(request.form["password"])
        db.session.add(Audit(user_id=user.id, action="settings.password", detail="Changed with an emailed link", at=now()))
        db.session.commit()
        FAILED.pop(user.email, None)
        session.clear()
        flash("Password changed. Sign in with the new one.", "success")
        return redirect(url_for("login"))
    return render_template("reset.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/reveal", methods=["POST"])
@owner
def reveal():
    """Show or hide full phone numbers."""
    from common.core import back
    session["reveal"] = not session.get("reveal")
    return back()


# ---------------------------------------------------------------- the admin of the whole website
ADMIN_ID = "admin@reconcilex.example"                             # fixed. The password is only in .env, never in the code


def admin_id():
    return (os.environ.get("ADMIN_EMAIL", "").strip() or ADMIN_ID).lower()


def the_admin():
    """The signed-in admin, or None for everybody else."""
    user = signed_in()
    return user if user and user.role == "admin" else None


@app.route("/admin")
def admin():
    """Every shop with counts only. The admin can never open the records of a shop here."""
    g.user = the_admin()
    if not g.user:
        return redirect(url_for("login"))
    count = lambda model: dict(db.session.query(model.user_id, db.func.count(model.id)).group_by(model.user_id).all())
    shops = User.query.filter_by(role="owner").order_by(User.id).all()
    orders, payments = count(Order), count(Payment)
    week_ago = now().date() - timedelta(days=7)
    totals = [("Shops", len(shops)), ("Used in the last 7 days", sum(bool(s.last_seen and s.last_seen > week_ago) for s in shops)),
              ("Paused", sum(bool(s.paused) for s in shops)), ("Orders", sum(orders.values()))]
    health = dict({"Database": "PostgreSQL" if ONLINE else "SQLite"}, **{name: "Key set" if on else "Not connected" for name, on in connected().items()})
    return render_template("admin.html", shops=shops, orders=orders, payments=payments, totals=totals, health=health)


@app.route("/admin/shops/<int:id>/<act>", methods=["POST"])
def admin_shop(id, act):
    """Pause or reactivate a shop. Nothing is ever deleted."""
    if not the_admin():
        return redirect(url_for("login"))
    shop = User.query.filter_by(id=id, role="owner").first_or_404()
    if act not in ("pause", "reactivate"):
        abort(404)
    shop.paused = act == "pause"
    db.session.add(Audit(user_id=shop.id, action=f"admin.{act}", detail="By the admin of the website", at=now()))
    db.session.commit()
    flash(f"{shop.shop} is {'paused' if shop.paused else 'active again'}.", "success")
    return redirect(url_for("admin"))


def ensure_admin():
    """Runs at every start. The admin exists only when ADMIN_PASSWORD is set, and always has exactly that password."""
    email, password = admin_id(), os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        return
    if len(password) < 10:
        app.logger.warning("ADMIN_PASSWORD needs at least 10 characters, so the admin account was not changed.")
        return
    user = User.query.filter_by(email=email).first()
    if user and user.role != "admin":
        app.logger.warning("The admin ID already belongs to a shop, so there is no admin account.")
        return
    if not user:
        db.session.add(User(email=email, pw=generate_password_hash(password), role="admin", shop="Admin"))
    elif not check_password_hash(user.pw, password):
        user.pw = generate_password_hash(password)
    User.query.filter(User.role == "admin", User.email != email).update({"pw": "!"})      # an older admin ID stops working
    db.session.commit()
