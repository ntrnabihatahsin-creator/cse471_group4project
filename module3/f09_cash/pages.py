"""F09 Cash, courier settlements and refunds. Cash is the sum of rules.cash_movements()."""
from flask import flash, redirect, render_template, url_for

from common.core import app, audit, BadInput, db, f, mine, money, now, owner, q, tk, today
from common.models import Order, Payment
from common.rules import add_refund
from module3.f09_cash.rules import cash_figures, cash_movements


@app.route("/cash")
@owner
def cash():
    moves = cash_movements()
    held = q(Order).join(Payment).filter(Payment.held.is_(True), Payment.status == "confirmed").all()
    return render_template("cash.html", figures=cash_figures(moves), moves=moves[::-1][:40], held=held,
                           transit=q(Order).filter_by(status="dispatched").all(),
                           refunds=q(Payment).filter_by(direction="out").order_by(Payment.id.desc()).limit(30).all())


@app.route("/orders/<int:id>/settle", methods=["POST"])
@owner
def settle(id):
    """The courier hands over the cash and keeps its fee."""
    order = mine(Order, id)
    held = [p for p in order.payments if p.held and p.status == "confirmed"]
    if not held:
        raise BadInput("The courier holds no money for this order.")
    fee = money("fee", "Courier fee", blank=order.courier_fee or 0)
    if fee > order.held:
        raise BadInput(f"The fee cannot be more than the {tk(order.held)} collected.")
    for payment in held:
        payment.held, payment.paid_at = False, now()
    order.courier_fee, order.settled_on = fee, today()
    audit("courier.settle", f"{order.code} fee {tk(fee)}")
    db.session.commit()
    flash(f"{order.code} settled.", "success")
    return redirect(url_for("cash"))


@app.route("/orders/<int:id>/refund", methods=["POST"])
@owner
def refund(id):
    order = mine(Order, id)
    add_refund(order, money("amount", blank=None, low=0.01), f("note", limit=160))
    db.session.commit()
    flash("Refund added. Mark it paid when you send the money.", "success")
    return redirect(url_for("order_detail", id=id))


@app.route("/refunds/<int:id>/<act>", methods=["POST"])
@owner
def refund_act(id, act):
    payment = mine(Payment, id)
    if payment.direction != "out" or payment.status != "pending" or act not in ("paid", "dismiss"):
        raise BadInput("This refund is already closed.")
    payment.status, payment.paid_at = "confirmed" if act == "paid" else "rejected", now()
    audit("refund." + act, f"{payment.order.code} {tk(payment.amount)}")
    db.session.commit()
    flash("Refund updated.", "success")
    return redirect(url_for("cash"))
