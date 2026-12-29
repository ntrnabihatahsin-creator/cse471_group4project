"""F05 rules: which order a payment belongs to, and everything that does not add up."""
from common.core import q, tk, today
from common.models import Audit, Order, Payment, Resolution
from common.rules import all_orders
from module1.f02_payments.rules import link_payment


def suggest(payment, orders):
    """Up to three likely orders, each with a confidence score and the reasons behind it."""
    found = []
    for order in orders:
        if not order.active or order.due <= 0:
            continue
        score, why = 0, []
        if abs(payment.amount - order.due) < 0.01:
            score += 50; why.append("amount equals the balance due")
        elif order.advance and abs(payment.amount - order.advance) < 0.01 and not order.paid:
            score += 45; why.append("amount equals the promised advance")
        elif payment.amount < order.due:
            score += 15; why.append("could be a partial payment")
        else:
            score -= 30; why.append("amount is more than the balance due")
        if payment.sender and payment.sender[-9:] == (order.customer.phone or "")[-9:]:
            score += 40; why.append("sender phone matches the customer")
        if -1 <= (payment.paid_at - order.created).days <= 30:
            score += 10; why.append("paid close to the order date")
        if score > 0:
            found.append((min(score, 100), order, why))
    return sorted(found, key=lambda row: -row[0])[:3]


CLEAR = 50                                                   # below this %, no order is shown as the likely one


def auto_match(payment):
    """Link only when one order is clearly right: 90% or more, and well ahead of the next one."""
    found = suggest(payment, q(Order).all())
    if found and found[0][0] >= 90 and (len(found) == 1 or found[0][0] - found[1][0] >= 20):
        link_payment(payment, found[0][1], automatic=True)
        return found[0][1]
    return None


def review_issues(orders=None, payments=None):
    """Everything that does not add up. Each has a fixed key, so a closed one stays closed."""
    orders = all_orders() if orders is None else orders
    payments = q(Payment).filter(Payment.direction == "in", Payment.status != "rejected").all() \
        if payments is None else payments
    closed = {r.key for r in q(Resolution).filter_by(closed=True)}
    issues, day = [], today()

    def add(key, kind, text, order=None, payment=None):
        if key not in closed:
            issues.append(dict(key=key, kind=kind, text=text, order=order, payment=payment))

    for event in q(Audit).filter_by(action="review.conflict"):
        add(f"conflict-{event.id}", "Amount conflict", event.detail)
    for p in payments:
        name = p.txn_id or f"{p.provider} payment without an ID"
        for proof in p.proofs:
            if proof.source == "buyer" and proof.result in ("Amount differs", "ID already used"):
                text = (f"the screenshot shows {tk(proof.amount)}, your record shows {tk(p.amount)}"
                        if proof.result == "Amount differs" else "sent again as a new payment")
                add(f"proof-{proof.id}", proof.result, f"{name}: {text}", p.order, p)
        if not p.verified and (day - p.paid_at.date()).days >= 2:
            add(f"unconfirmed-{p.id}", "Not confirmed", f"{name}: {tk(p.amount)} has no merchant record", p.order, p)
        if not p.order_id:
            add(f"noorder-{p.id}", "No order", f"{name}: {tk(p.amount)} is not linked to any order", None, p)
    for o in orders:
        if o.active and o.paid > o.total:
            add(f"over-{o.id}", "Overpaid", f"{o.code} received {tk(o.paid)} for a {tk(o.total)} order", o)
        elif o.status == "delivered" and o.due > 0:
            add(f"short-{o.id}", "Short payment", f"{o.code} was delivered with {tk(o.due)} unpaid", o)
        elif o.active and not o.paid and o.due > 0 and o.due_date < day and o.status != "dispatched":
            add(f"nopay-{o.id}", "No payment", f"{o.code} is past its date with no payment", o)
    by_sender = {}
    for p in payments:
        if p.sender:
            by_sender.setdefault((p.sender, p.amount), []).append(p)
    for group in by_sender.values():
        group.sort(key=lambda p: p.paid_at)
        for a, b in zip(group, group[1:]):
            if (b.paid_at - a.paid_at).total_seconds() < 600:
                add(f"dup-{a.id}-{b.id}", "Possible duplicate",
                    f"{a.txn_id or 'No ID'} and {b.txn_id or 'No ID'}: same sender and amount within 10 minutes", None, b)
    return issues


def match_rows(orders):
    """Every customer payment and how its matching stands. The dashboard uses the same counts.
    Courier settlements are left out: they arrive already tied to their order."""
    payments = q(Payment).filter(Payment.direction == "in", Payment.status != "rejected",
                                 Payment.source != "courier").order_by(Payment.id.desc()).all()
    unpaid, rows = [o for o in orders if o.due > 0], []              # only these can still receive a payment
    for payment in payments:
        found = [row for row in suggest(payment, unpaid) if row[0] >= CLEAR] if not payment.order_id else []
        status = "matched" if payment.order_id and payment.verified else \
                 "review" if payment.order_id or found else "unmatched"
        rows.append(dict(p=payment, order=payment.order or (found[0][1] if found else None),
                         score=found[0][0] if found else None, status=status))
    counts = {s: sum(r["status"] == s for r in rows) for s in ("matched", "review", "unmatched")}
    return rows, counts
