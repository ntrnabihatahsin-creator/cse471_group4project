"""F09 rules: every movement of cash, and their sum."""
from flask import g

from common.core import once, q
from common.models import Expense, Payment, Purchase, SupplierPayment
from common.rules import all_orders


def cash_movements():
    """Every event that changed cash, oldest first. Available cash is simply their sum."""
    return once("cash", find_movements)


def find_movements():
    rows, orders = [], all_orders()                          # loading all orders once is much faster than one by one

    def add(day, kind, text, amount, order=None):
        if amount:
            rows.append(dict(day=day, kind=kind, text=text, amount=round(amount, 2), order=order))

    for p in q(Payment).filter(Payment.status == "confirmed", Payment.verified.is_(True), Payment.held.is_(False)):
        sign = 1 if p.direction == "in" else -1
        kind = "Refund" if sign < 0 else "Courier settlement" if p.source == "courier" else "Customer payment"
        add(p.paid_at.date(), kind, f"{p.txn_id} {p.provider}", sign * p.amount, p.order)
    for o in orders:
        if o.settled_on:
            add(o.settled_on, "Courier fee", f"{o.courier or 'Courier'} for {o.code}", -(o.courier_fee or 0), o)
    purchases = q(Purchase).all()                            # noqa: F841  kept in memory for the next lines
    for s in q(SupplierPayment):
        add(s.paid_on, "Supplier payment", s.purchase.supplier.name, -s.amount)
    for e in q(Expense).filter(Expense.kind.in_(["paid", "vat"])):
        add(e.paid_on, "VAT remitted" if e.kind == "vat" else "Expense", f"{e.category} {e.note}".strip(), -e.amount)
    return sorted(rows, key=lambda row: row["day"])


def cash_figures(moves=None):
    moves = cash_movements() if moves is None else moves

    def total(kind):
        return round(sum(m["amount"] for m in moves if m["kind"] == kind), 2)

    held = sum(p.amount for p in q(Payment).filter_by(held=True, status="confirmed"))
    return dict(cash=round((g.user.opening_cash or 0) + sum(m["amount"] for m in moves), 2), held=round(held, 2),
                received=round(total("Customer payment") + total("Courier settlement"), 2),
                fees=-total("Courier fee"), refunds=-total("Refund"))
