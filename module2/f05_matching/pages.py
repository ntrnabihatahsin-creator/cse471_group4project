"""F05 Payment matching and discrepancy review. Scores come from rules.suggest()."""
from flask import flash, g, redirect, render_template, request, url_for

from common.core import app, audit, BadInput, db, f, mine, now, owner, q, tk
from common.models import Order, Payment, Resolution
from common.rules import all_orders
from module1.f02_payments.rules import check_refunds, link_payment
from module2.f05_matching.rules import CLEAR, match_rows, review_issues, suggest


def without_order():
    """Payments that still need an order, newest first."""
    return q(Payment).filter(Payment.direction == "in", Payment.status != "rejected", Payment.source != "courier",
                             Payment.order_id.is_(None)).order_by(Payment.id.desc())


def next_payment(id):
    """The next one down the list, so that skipping never goes round in a circle."""
    return without_order().filter(Payment.id < id).first()


@app.route("/reconcile")
@owner
def reconcile():
    rows, counts = match_rows(all_orders())
    show = request.args.get("status", "all")
    if show == "waiting":                                          # not in the owner's own wallet record yet
        rows = [r for r in rows if not r["p"].verified]
    else:
        rows = [r for r in rows if show in ("all", r["status"])]
    return render_template("reconcile.html", rows=rows[:100], total=len(rows), show=show,
                           counts=counts, issues=review_issues(),
                           history=q(Resolution).order_by(Resolution.id.desc()).limit(30).all())


@app.route("/reconcile/payment/<int:id>")
@owner
def reconcile_review(id):
    payment = mine(Payment, id)
    open_orders = [o for o in q(Order).order_by(Order.id.desc()) if o.due > 0] if not payment.order_id else []
    found = suggest(payment, open_orders)
    wanted = request.args.get("order", type=int)
    order = payment.order or next((o for o in open_orders if o.id == wanted), None) or (found[0][1] if found and found[0][0] >= CLEAR else None)
    score, why = next(((s, w) for s, o, w in found if o is order), (None, []))
    problems = [i for i in review_issues() if i["payment"] is payment and i["key"].startswith("proof-")]
    return render_template("reconcile_review.html", problems=problems, p=payment, order=order, choices=open_orders, score=score, why=why,
                           found=found, following=next_payment(id), waiting=without_order().count())


@app.route("/reconcile/payment/<int:id>/<act>", methods=["POST"])
@owner
def reconcile_act(id, act):
    payment = mine(Payment, id)
    if act == "match":
        order = mine(Order, f("order"))
        link_payment(payment, order, allow_over=f("over") == "on")
        db.session.commit()
        if not payment.verified:                             # stay here: the next step is to confirm it
            flash(f"Matched to {order.code}, but not confirmed yet. Check your wallet, then confirm it below.", "warning")
            return redirect(url_for("reconcile_review", id=id))
        flash(f"Matched to {order.code}. Due is now {tk(order.due)}.", "success")
        following = next_payment(id)
        return redirect(url_for("reconcile_review", id=following.id) if following else url_for("reconcile"))
    elif act == "undo":
        if not payment.order_id or payment.source == "courier" or payment.direction != "in":
            raise BadInput("This match cannot be undone.")
        if payment.order.refunded:
            raise BadInput("A refund was already paid on this order.")
        check_refunds(payment)
        audit("payment.unmatch", f"{payment.order.code} -/- {payment.txn_id} {tk(payment.amount)}")
        payment.order_id = None
        flash("Match undone. The payment is free to match again.", "success")
    db.session.commit()
    return redirect(url_for("reconcile_review", id=id))


@app.route("/discrepancies", methods=["POST"])
@owner
def discrepancies():
    """Record the owner's decision. 'comment' keeps the issue open, 'close' removes it from the list."""
    issue = next((i for i in review_issues() if i["key"] == f("key")), None)
    if not issue:
        raise BadInput("That issue is already closed.")
    note, close = f("note"), f("decision") == "close"
    if not note:
        raise BadInput("Write a short reason first.")
    db.session.add(Resolution(user_id=g.user.id, key=issue["key"], title=issue["text"][:200], note=note, closed=close, at=now()))
    audit("review.close" if close else "review.comment", issue["text"])
    db.session.commit()
    flash("Decision saved.", "success")
    if f("from") == "payment" and issue["payment"]:
        return redirect(url_for("reconcile_review", id=issue["payment"].id))
    return redirect(url_for("reconcile", _anchor="issues"))
