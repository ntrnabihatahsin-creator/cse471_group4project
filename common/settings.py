"""Shop setup, automation settings, connections, backup and restore."""
import json
import re
import secrets
from datetime import date, datetime

from flask import Response, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from common import models
from common.core import app, audit, BadInput, db, f, money, now, owner, q, sign_in, whole


def file_id(text):
    """Accepts the whole Google link or only the ID in it."""
    m = re.search(r"/d/([A-Za-z0-9_-]{20,})", text)
    return m.group(1) if m else text


@app.route("/settings", methods=["GET", "POST"])
@owner
def settings_page():
    u = g.user
    if request.method == "POST":
        u.shop, u.owner_name = f("shop", limit=80) or u.shop, f("owner_name", limit=80)
        u.opening_cash = money("opening_cash", low=None)
        u.vat_rate, u.target_margin = min(money("vat_rate"), 100), min(money("target_margin", blank=30), 90)
        u.wallet_fee_pct, u.courier_fee = min(money("wallet_fee_pct", "Wallet fee"), 9), money("courier_fee")
        u.profit_goal = money("profit_goal", "Profit goal")
        u.vat_day = min(max(whole("vat_day", "VAT day", blank=15), 1), 28)
        u.providers, u.couriers = f("providers") or u.providers, f("couriers") or u.couriers
        u.google_form_id, u.google_sheet_id = file_id(f("google_form_id"))[:120], file_id(f("google_sheet_id"))[:120]
        if not u.is_demo:                                          # the shared demo shop never sends email
            u.notify_email = f("notify_email", limit=120)
        for name in ("auto_match", "cloud_ocr", "notify_alerts", "notify_monthly"):
            setattr(u, name, f(name) == "on")
        audit("settings.save")
        db.session.commit()
        flash("Settings saved.", "success")
        return redirect(url_for("settings_page"))
    return render_template("settings.html", log=q(models.Audit).order_by(models.Audit.id.desc()).limit(40).all())


@app.route("/settings/<act>", methods=["POST"])
@owner
def settings_act(act):
    if g.user.is_demo and act in ("password", "restore"):
        raise BadInput("This is not available in the shared demo shop.")
    if act == "password":
        if not check_password_hash(g.user.pw, request.form.get("old", "")):
            raise BadInput("The current password is incorrect.")
        if len(request.form.get("new", "")) < 8:
            raise BadInput("Use a password of at least 8 characters.")
        g.user.pw = generate_password_hash(request.form["new"])
        audit("settings.password")
        sign_in(g.user)                                            # other browsers are signed out, this one stays
        flash("Password changed.", "success")
    elif act == "key":
        g.user.api_key = secrets.token_hex(24)
        audit("settings.key")
        flash("New API key made. The old one stopped working.", "success")
    elif act == "restore":
        restore(request.files.get("file"))
        flash("Backup restored.", "success")
    db.session.commit()
    return redirect(url_for("settings_page"))


# ---------------------------------------------------------------- backup and restore
# Parents come before children, so every link can be rebuilt with its new id.
TABLES = [models.Customer, models.Product, models.Supplier, models.Order, models.OrderItem, models.Installment, models.Payment,
          models.Proof, models.StockMove, models.Purchase, models.PurchaseItem, models.SupplierPayment, models.Expense,
          models.Resolution, models.Audit]


def shop_rows(model):
    """Order lines and similar tables have no user_id, so they are found through their parent."""
    if hasattr(model, "user_id"):
        return q(model).order_by(model.id)
    parent = models.Purchase if model is models.PurchaseItem else models.Order
    return model.query.join(parent).filter(parent.user_id == g.user.id).order_by(model.id)


def shop_text():
    """All records of this shop as text."""
    data = {"app": "ReconcileX", "version": 2, "made": now().isoformat(), "shop": g.user.shop, "tables": {}}
    for model in TABLES:
        data["tables"][model.__tablename__] = [
            {c.name: getattr(row, c.name) for c in model.__table__.columns if c.name != "user_id"} for row in shop_rows(model)]
    return json.dumps(data, default=lambda v: v.isoformat(), ensure_ascii=False, indent=1)


@app.route("/backup")
@owner
def backup():
    text = shop_text()
    audit("backup.download")                                       # Home reminds the owner when this is old
    db.session.commit()
    return Response(text, mimetype="application/json",
                    headers={"Content-Disposition": f"attachment; filename=reconcilex-backup-{now():%Y-%m-%d}.json"})


def restore(file):
    """Only into an empty shop, so a restore can never overwrite or mix records."""
    if not file or not file.filename:
        raise BadInput("Choose a backup file.")
    if any(q(m).first() for m in (models.Customer, models.Product, models.Supplier, models.Expense, models.Payment)):
        raise BadInput("Restore works only in a new, empty shop. Register a new account first.")
    try:
        put_rows(json.load(file)["tables"])
    except (KeyError, ValueError, TypeError, AttributeError):
        raise BadInput("This is not a valid ReconcileX backup. Nothing was restored.")
    audit("settings.restore")


def put_rows(tables):
    """Add the records of a backup to this shop. Each table goes in as a whole, which is quick on an online database."""
    new_ids = {}
    for model in TABLES:
        made = []
        for old in tables.get(model.__tablename__, []):
            row = model(**{"user_id": g.user.id} if hasattr(model, "user_id") else {})
            for column in model.__table__.columns:
                if column.name in ("id", "user_id") or column.name not in old:    # an older backup lacks newer columns
                    continue
                value = old[column.name]
                if value is not None and column.foreign_keys:
                    parent = next(iter(column.foreign_keys)).column.table.name
                    value = new_ids[parent, value]
                elif value is not None and column.type.python_type is datetime:
                    value = datetime.fromisoformat(value)
                elif value is not None and column.type.python_type is date:
                    value = date.fromisoformat(value)
                setattr(row, column.name, value)
            made.append((old["id"], row))
        db.session.add_all([row for _, row in made])
        db.session.flush()                                     # now every new row has its id
        for old_id, row in made:
            new_ids[model.__tablename__, old_id] = row.id
