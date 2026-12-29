"""F01 rules: customers, new orders, installments and promised dates."""
from datetime import timedelta

from flask import g

from common.core import audit, BadInput, db, dt, now, q, tk
from common.models import Customer, Installment, Order, OrderItem


def find_customer(name, phone, address=""):
    """One profile per phone number: find it, or create it."""
    customer = q(Customer).filter_by(phone=phone).first()
    if not customer:
        customer = Customer(user_id=g.user.id, name=name or "Unnamed", phone=phone, address=address)
        db.session.add(customer)
        db.session.flush()
    elif address and not customer.address:
        customer.address = address
    return customer


def make_order(customer, lines, source="manual", terms="", advance=0, promised=None, source_ref="",
               address="", delivery=0, discount=0):
    """lines = [(product, quantity)]"""
    if not lines:
        raise BadInput("Add at least one product.")
    last = q(Order).order_by(Order.id.desc()).first()
    number = int(last.code[3:]) + 1 if last else 1001
    order = Order(user_id=g.user.id, customer=customer, code=f"ORD{number}", source=source, terms=terms,
                  advance=advance, promised=promised, source_ref=source_ref, created=now(),
                  address=address or customer.address or "", delivery=delivery, discount=discount,
                  vat_rate=g.user.vat_rate or 0)
    for product, qty in lines:
        order.items.append(OrderItem(product_id=product.id, name=product.label, qty=qty,
                                     price=product.price, cost=product.cost))
    check_discount(order)
    if advance > order.total:
        raise BadInput("The advance cannot be more than the order total.")
    db.session.add(order)
    db.session.flush()
    audit("order.create", f"{order.code} from {source}, total {tk(order.total)}")
    return order


def check_discount(order):
    if (order.discount or 0) > order.goods:
        raise BadInput("The discount cannot be more than the products cost.")


def split_installments(order, count, first_day, gap_days=30):
    """Divide what is still due into equal parts."""
    if order.due <= 0:
        raise BadInput("Nothing is due on this order.")
    if not 2 <= count <= 12:
        raise BadInput("Choose 2 to 12 installments.")
    order.installments.clear()
    part = round(order.due / count, 2)
    for i in range(count):
        amount = part if i < count - 1 else round(order.due - part * (count - 1), 2)
        order.installments.append(Installment(due_on=first_day + timedelta(days=gap_days * i), amount=amount))
    order.promised = first_day
    audit("order.installments", f"{order.code} due split into {count} parts")


def change_promise(order, new):
    """A promised payment date. Every change stays in the order's history."""
    if new != order.promised:
        moved = order.promised and new
        audit("order.promise" if moved else "order.edit", f"{order.code} promised date: {dt(order.promised) or 'none'} -> {dt(new) or 'none'}")
        order.promised = new
