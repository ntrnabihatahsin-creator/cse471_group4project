"""F04 rules: the steps of an order, and what each step does to stock and money."""
from flask import g

from common.core import audit, BadInput, db, now, tk, to_money, today
from common.models import Payment
from common.rules import add_refund
from module1.f03_inventory.rules import move_stock


NEXT = {  # the only moves an order may make
    "new": ["confirmed", "cancelled"],
    "confirmed": ["packed", "cancelled"],
    "packed": ["dispatched", "cancelled"],
    "dispatched": ["delivered", "returned"],
    "delivered": ["returned"],
    "returned": [], "cancelled": [],
}


def set_status(order, new, form=None):
    form = form or {}
    if new not in NEXT.get(order.status, []):
        raise BadInput(f"{order.code} is {order.status}. It cannot be changed to {new or 'nothing'}.")

    if new == "confirmed":                                   # reserve
        need = {}
        for item in order.items:
            need[item.product] = need.get(item.product, 0) + item.qty
        for product, qty in need.items():
            if product.available < qty:
                raise BadInput(f"Only {product.available} of {product.label} available, {qty} needed.")

    elif new == "dispatched":                                # deduct
        order.courier = (form.get("courier") or "").strip()[:40]
        order.tracking = (form.get("tracking") or "").strip()[:60]
        order.cod_amount = to_money(form.get("cod"), "Cash on delivery", blank=order.due)
        if order.cod_amount > order.due:
            raise BadInput(f"Cash on delivery cannot be more than the {tk(order.due)} due.")
        order.courier_fee = g.user.courier_fee or 0          # estimate until the courier settles
        order.dispatched_on = today()
        for item in order.items:
            move_stock(item.product, -item.qty, "dispatch " + order.code)
        order.deducted = True

    elif new == "delivered":                                 # the courier now holds the cash
        if order.cod_amount > 0:
            db.session.add(Payment(user_id=g.user.id, order=order, txn_id="COD-" + order.code,
                                   txn_key="COD-" + order.code, amount=min(order.cod_amount, order.due),
                                   provider="COD", source="courier", verified=True, held=True, paid_at=now(),
                                   note=f"Cash on delivery held by {order.courier or 'courier'}"))

    elif new == "returned":                                  # restore, and plan the refund
        order.return_reason = (form.get("reason") or "").strip()[:120]
        order.resellable = form.get("resellable") == "on"
        if not order.settled_on:                             # a settled fee is already in the cash records
            order.courier_fee = to_money(form.get("fee"), "Courier fee", blank=order.courier_fee or 0)
        if order.resellable:
            for item in order.items:
                move_stock(item.product, item.qty, "return " + order.code)
        for payment in order.payments:
            if payment.held:                                 # the courier gives this back to the customer
                payment.status, payment.held = "rejected", False
                payment.note = "Returned to the customer by the courier"
        owed = round(order.received - order.refunded, 2)
        if owed > 0:
            add_refund(order, owed, "Order returned")

    order.status = new
    audit("order.status", f"{order.code} -> {new}")
