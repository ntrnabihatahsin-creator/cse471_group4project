"""Rules that several features need. Rules of one feature are in the rules.py of its own folder."""
from flask import g

from common.core import audit, BadInput, db, now, once, q, tk
from common.models import Expense, Order, Payment


def all_orders():
    """Every order of this shop with its items and payments. One page asks for it several times, so it is kept."""
    return once("orders", lambda: q(Order).all())


def add_refund(order, amount, note=""):
    waiting = sum(p.amount for p in order.payments if p.direction == "out" and p.status == "pending")
    limit = round(order.received - order.refunded - waiting, 2)
    if amount <= 0:
        raise BadInput("Enter a refund above zero.")
    if amount > limit + 0.009:
        raise BadInput(f"At most {tk(max(limit, 0))} can be refunded on {order.code}.")
    number = sum(p.direction == "out" for p in order.payments) + 1
    db.session.add(Payment(user_id=g.user.id, order=order, direction="out", amount=amount, provider="Refund",
                           txn_id=f"RF-{order.code}-{number}", txn_key=f"RF-{order.code}-{number}",
                           source="owner", status="pending", note=note[:160], paid_at=now()))
    audit("refund.request", f"{order.code} {tk(amount)}")


def all_expenses():
    return once("expenses", lambda: q(Expense).all())
