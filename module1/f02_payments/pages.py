"""F02 Payment inbox: read wallet messages and screenshots, check them, keep the proof history."""
import base64
from datetime import datetime

from flask import flash, g, redirect, render_template, request, url_for
from sqlalchemy.orm import selectinload

from common import extract
from common.apis import shrink
from common.core import app, audit, BadInput, db, f, mine, money, now, owner, q, search_words, tk, to_money
from common.models import Order, Payment, Proof, Resolution
from module1.f02_payments.ai_reader import add_ai
from module1.f02_payments.rules import add_payment, check_payment, check_refunds, confirm_payment, txn_key


@app.route("/payments")
@owner
def payments():
    return show_page()


def show_page(drafts=None, source="buyer"):
    search, like = search_words()
    rows = q(Payment).filter_by(direction="in").options(selectinload(Payment.order)).order_by(Payment.id.desc())
    if search:
        rows = rows.filter(db.or_(Payment.txn_id.ilike(like, escape="\\"), Payment.sender.like(like, escape="\\"), Payment.order.has(Order.code.ilike(like, escape="\\"))))
    page = rows.paginate(per_page=25, error_out=False)
    for draft in drafts or []:                                     # the message itself often shows who sent it
        draft["wrong"] = extract.who_sent(draft.get("text")) not in ("", source)
    return render_template("payments.html", page=page, search=search, drafts=drafts, source=source,
                           providers=[p.strip() for p in (g.user.providers or "").split(",") if p.strip()])


@app.route("/payments/read", methods=["GET", "POST"])
@owner
def payments_read():
    """Text and any number of images -> drafts. Images stay in memory and are never saved."""
    if request.method == "GET":
        return redirect(url_for("payments"))
    source = "merchant" if f("source") == "merchant" else "buyer"
    drafts = [extract.parse_payment(text) for text in extract.split_messages(f("text", limit=20000))]
    for image in request.files.getlist("images")[:10]:
        if image.filename:
            data = image.read()
            text, problem = extract.read_image(data, extract.score_payment, g.user.cloud_ocr)
            if text.strip() or f("ai") and "not a readable image" not in problem:      # the image goes back to the owner's screen only
                small = base64.b64encode(shrink(data, 200_000)).decode()
                drafts.append(dict(extract.parse_payment(text), image="data:image/jpeg;base64," + small))
            else:
                flash(f"{image.filename}: {problem or 'no text was found.'}", "warning")
    if f("ai") and drafts:
        problem = add_ai(drafts)
        if problem:
            flash(problem, "warning")
        found = [d for d in drafts if d["text"] or d["txn_id"] or d["amount"]]
        if len(found) < len(drafts):                               # neither reader could read these
            flash(f"Screenshots that could not be read: {len(drafts) - len(found)}. Type those payments by hand.", "warning")
        drafts = found
    if not drafts:
        flash("Paste a message or choose an image first.", "warning")
        return redirect(url_for("payments"))
    flash(f"{len(drafts)} read. Check each one, then save.", "info")
    return show_page(drafts, source)


@app.route("/payments/save", methods=["GET", "POST"])
@owner
def payments_save():
    if request.method == "GET":
        return redirect(url_for("payments"))
    source = "merchant" if f("source") == "merchant" else "buyer"
    failed = []
    fields = ("txn_id", "amount", "provider", "sender", "paid_at", "text")
    for values in zip(*(request.form.getlist(name) for name in fields)):
        row = dict(zip(fields, values))
        try:
            with db.session.begin_nested():                       # one bad row does not stop the others
                _, message, colour = add_payment(read_row(row), source)
            flash(f"{row['txn_id'] or row['provider']}: {message}", colour)
        except BadInput as error:
            flash(f"{row['txn_id'] or 'Payment'}: {error}", "danger")
            failed.append(dict(row, paid_at=typed_date(row["paid_at"])))
    db.session.commit()
    return show_page(failed, source) if failed else redirect(url_for("payments"))


@app.route("/orders/<int:id>/payment", methods=["POST"])
@owner
def order_payment(id):
    """A payment typed on the order page. It belongs to that order, so there is nothing to match."""
    order, provider = mine(Order, id), f("provider", limit=20)
    cash = provider.lower() == "cash"
    source = "merchant" if cash or f("source") == "merchant" else "buyer"       # cash is in the owner's hand
    if source == "merchant" and not cash and not f("txn_id"):
        raise BadInput("Type the transaction ID from your wallet, or choose Cash.")
    row = {name: request.form.get(name, "") for name in ("txn_id", "amount", "sender", "paid_at")}
    _, message, colour = add_payment(read_row(dict(row, provider=provider, text="")), source, order, f("over") == "on")
    db.session.commit()
    flash(f"{message} {order.code} has {tk(order.due)} due now.", colour)
    return redirect(url_for("order_detail", id=id))


def typed_date(text):
    """The date the owner typed, or None when it is empty or not a date."""
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def read_row(row):
    try:
        paid_at = datetime.fromisoformat(row["paid_at"]) if row["paid_at"] else now()
    except ValueError:
        raise BadInput("Choose a valid date and time.")
    return {"txn_id": row["txn_id"].strip()[:30], "amount": to_money(row["amount"], blank=None, low=0.01),
            "provider": row["provider"].strip()[:20], "sender": extract.find_phone(row["sender"]) or row["sender"].strip()[:20],
            "paid_at": paid_at, "text": row["text"]}


@app.route("/payments/<int:id>/edit", methods=["GET", "POST"])
@owner
def payment_edit(id):
    payment = mine(Payment, id)
    if payment.direction != "in" or payment.source == "courier" or payment.status == "rejected":
        raise BadInput("This payment cannot be edited.")
    if request.method == "POST":
        amount, txn_id = money("amount", low=0.01, blank=None), f("txn_id", limit=30).upper()
        if payment.order_id and abs(amount - payment.amount) > 0.009:
            raise BadInput("Undo the match before changing the amount.")
        clash = q(Payment).filter(Payment.txn_key == txn_key(txn_id), Payment.id != id, Payment.status != "rejected").first()
        if txn_id and clash:
            raise BadInput("Another payment already has that transaction ID. If it is the same money, use Confirm payment to join them.")
        check_payment(txn_id)
        changed = abs(amount - payment.amount) > 0.009 or txn_id != payment.txn_id
        if payment.verified and changed:                     # received money was changed, so the owner must check it again
            check_refunds(payment)
            payment.verified, payment.note = False, ""
        audit("payment.edit", f"{payment.txn_id} {tk(payment.amount)} -> {txn_id} {tk(amount)}")
        payment.txn_id, payment.txn_key, payment.amount = txn_id, txn_key(txn_id), amount
        payment.provider, payment.sender = f("provider", limit=20), f("sender", limit=20)
        db.session.commit()
        flash("Payment updated. The old values are in the audit log."
              + ("" if payment.verified else " It does not count until you confirm it."), "success" if payment.verified else "warning")
        return redirect(url_for("reconcile_review", id=id))
    return render_template("payment_edit.html", p=payment)


@app.route("/payments/<int:id>/reject", methods=["POST"])
@owner
def payment_reject(id):
    """A wrong payment is set aside, never erased."""
    payment = mine(Payment, id)
    if payment.direction != "in" or payment.source == "courier":
        raise BadInput("This payment cannot be rejected.")
    if payment.status == "rejected":
        raise BadInput("This payment is already rejected.")
    check_refunds(payment)
    payment.status, payment.order_id = "rejected", None
    audit("payment.reject", f"{payment.txn_id} {tk(payment.amount)}")
    db.session.commit()
    flash("Payment rejected. It stays in the history but no longer counts.", "success")
    return redirect(url_for("payments"))


@app.route("/payments/<int:id>/confirm", methods=["POST"])
@owner
def payment_confirm(id):
    """The owner checked the wallet: the money of this proof really arrived."""
    if f("checked") != "on":
        raise BadInput("Look in your wallet first, then tick the box.")
    payment = mine(Payment, id)
    kept = confirm_payment(payment, f("txn_id", limit=30), f("over") == "on")
    db.session.commit()
    text = "Payment confirmed." if kept is payment else f"Joined with your wallet record {kept.txn_id}. The money counts once."
    flash(text + (f" {kept.order.code} has {tk(kept.order.due)} due now." if kept.order else " Now match it to an order."), "success")
    return redirect(url_for("reconcile_review", id=kept.id))


@app.route("/payments/<int:id>/restore", methods=["POST"])
@owner
def payment_restore(id):
    """Undo a rejection. The payment waits again, so nothing counts before the owner confirms it."""
    payment = mine(Payment, id)
    if payment.direction != "in" or payment.source == "courier" or payment.status != "rejected" or payment.note.startswith("Joined"):
        raise BadInput("This payment cannot be brought back.")
    if payment.txn_key and q(Payment).filter(Payment.txn_key == payment.txn_key, Payment.id != id, Payment.status != "rejected").first():
        raise BadInput("Another payment has that transaction ID now.")
    payment.status, payment.verified, payment.note = "confirmed", False, ""
    audit("payment.restore", f"{payment.txn_id or 'No ID'} {tk(payment.amount)}")
    db.session.commit()
    flash("The payment is back. It does not count until you confirm it.", "success")
    return redirect(url_for("reconcile_review", id=id))


def proofs_to_review():
    """Proofs that still need the owner: not confirmed, no ID, another amount, or an ID that was used before."""
    closed = [r.key[6:] for r in q(Resolution).filter_by(closed=True) if r.key.startswith("proof-")]
    problem = db.and_(Proof.source == "buyer", db.or_(Proof.reused.is_(True), Proof.amount != Payment.amount),
                      Proof.id.not_in([int(key) for key in closed]))
    return q(Proof).join(Payment, Proof.payment_id == Payment.id).filter(
        Payment.status != "rejected", db.or_(Payment.verified.is_(False), problem))


@app.route("/proofs")
@owner
def proofs():
    review, show = proofs_to_review(), "review" if request.args.get("show") == "review" else "all"
    page = (review if show == "review" else q(Proof)).order_by(Proof.id.desc()).paginate(per_page=25, error_out=False)
    todo = {proof.id for proof in review.filter(Proof.id.in_([p.id for p in page.items]))}
    return render_template("proofs.html", page=page, show=show, todo=todo, waiting=review.count())
