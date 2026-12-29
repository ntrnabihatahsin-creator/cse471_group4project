"""F10 rules: the Today list and the money guide."""
import math
from datetime import timedelta

from flask import g

from common.core import db, many, q, tk, today
from common.models import Expense, Payment, Product, Purchase, StockMove
from common.rules import all_orders
from module1.f03_inventory.rules import reserved_stock
from module2.f05_matching.rules import review_issues
from module3.f11_expenses.rules import vat_deadline, vat_figures, vat_months


def action_items(soon_days=7):
    """The Today list: (priority, kind, text, amount, page, id). 1 is the most urgent."""
    day, soon = today(), today() + timedelta(days=soon_days)
    orders, items = all_orders(), []

    def add(priority, kind, text, amount=0, page="dashboard", **args):
        items.append(dict(priority=priority, kind=kind, text=text, amount=amount, page=page, args=args))

    def when(date_):
        late = (day - date_).days
        return f"{many(late, 'day')} late" if late > 0 else "due today" if late == 0 else f"due {date_:%d %b}"

    for issue in review_issues(orders):
        if issue["payment"]:
            add(1 if issue["kind"] in ("Amount differs", "ID already used", "Amount conflict") else 2, issue["kind"],
                issue["text"], page="reconcile_review", id=issue["payment"].id)
        elif issue["order"] and issue["kind"] == "Overpaid":
            add(2, issue["kind"], issue["text"], page="order_detail", id=issue["order"].id)
    for o in orders:
        late = [(d, a) for d, a in o.schedule if d <= day]
        if late and o.status != "dispatched":
            add(1, "Payment overdue" if late[0][0] < day else "Payment due today",
                f"{o.code} · {o.customer.name} · {when(late[0][0])}", sum(a for _, a in late), "order_detail", id=o.id)
        if o.status == "dispatched" and o.dispatched_on and (day - o.dispatched_on).days >= 7:
            add(2, "Delivery delayed", f"{o.code} with {o.courier or 'courier'} for {(day - o.dispatched_on).days} days",
                o.cod_amount, "order_detail", id=o.id)
        if o.held:
            add(3, "Courier settlement", f"{o.code} · held by {o.courier or 'courier'}", o.held, "cash")
        for p in o.payments:
            if p.direction == "out" and p.status == "pending":
                add(2, "Refund to pay", f"{o.code} · {p.note}", p.amount, "cash")
    for p in q(Purchase).filter_by(status="received"):
        if p.due > 0 and (p.due_on is None or p.due_on <= soon):
            add(2 if p.due_on and p.due_on < day else 3, "Supplier bill",
                f"{p.supplier.name} · {when(p.due_on) if p.due_on else 'no due date'}", p.due, "supplier_detail", id=p.supplier_id)
    for e in q(Expense).filter_by(kind="due"):
        if e.due_on is None or e.due_on <= soon:
            add(2 if e.due_on and e.due_on < day else 3, "Bill due",
                f"{e.category} {e.note} · {when(e.due_on) if e.due_on else 'no due date'}", e.amount, "expenses")
    unpaid = [m for m in vat_months() if m["left"] > 0 and m["due_on"] <= soon]      # only months that have ended
    if unpaid:
        add(2 if unpaid[0]["due_on"] < day else 3, "VAT deadline", f"{unpaid[0]['start']:%B %Y} · {when(unpaid[0]['due_on'])}",
            round(sum(m["left"] for m in unpaid), 2), "expenses")
    reserved = reserved_stock()
    for p in q(Product).filter_by(active=True):
        available = p.stock - reserved.get(p.id, 0)
        if available <= p.low:
            add(4, "Low stock", f"{p.label}: {available} available", page="inventory")
        if p.expires and p.stock > 0 and p.expires <= day + timedelta(days=30):
            add(2 if p.expires < day else 3, "Expired" if p.expires < day else "Expires soon",
                f"{p.label}: {p.stock} on the shelf, {p.expires:%d %b %Y}", page="product_edit", id=p.id)
    return sorted(items, key=lambda i: i["priority"])


def coming_bills(days=30):
    """What the shop must pay in the next days: {name: amount}. Late bills are included."""
    until = today() + timedelta(days=days)
    soon = lambda day: day is None or day <= until
    bills = {"suppliers": sum(p.due for p in q(Purchase).filter_by(status="received") if soon(p.due_on)),
             "bills": sum(e.amount for e in q(Expense).filter_by(kind="due") if soon(e.due_on)),
             "refunds": sum(p.amount for p in q(Payment).filter_by(direction="out", status="pending")),
             "VAT": max(vat_figures()["payable"], 0) if soon(vat_deadline()) else 0}
    return {name: round(amount, 2) for name, amount in bills.items() if amount > 0}


def break_even(figures):
    """(sales needed to pay the running costs, % kept from each sale). None when a sale leaves nothing or there are no sales."""
    if not figures["sales"]:
        return None, None
    costs = figures["costs"]
    running = costs["ads"] + costs["other"]                              # paid even when nothing is sold
    kept = (figures["sales"] - (sum(costs.values()) - running)) / figures["sales"]
    return (running / kept if kept > 0 else None), kept * 100


def stock_advice(orders):
    """(products that run out within 14 days, products that nobody bought for 60 days)."""
    day, held, sold, last_sale = today(), reserved_stock(), {}, {}
    active = [o for o in orders if o.active]
    age = (day - min((o.created.date() for o in active), default=day)).days + 1
    span = min(age, 30)                                                  # a young shop has fewer days to look at
    for o in active:
        for i in o.items:
            last_sale[i.product_id] = max(last_sale.get(i.product_id, o.created.date()), o.created.date())
            if (day - o.created.date()).days < span:
                sold[i.product_id] = sold.get(i.product_id, 0) + i.qty
    arrived = dict(db.session.query(StockMove.product_id, db.func.min(StockMove.at)).filter(
        StockMove.user_id == g.user.id).group_by(StockMove.product_id))
    ending, slow = [], []
    for p in q(Product).filter_by(active=True):
        left = max(p.stock - held.get(p.id, 0), 0)
        if span >= 7 and sold.get(p.id, 0) >= 3:                         # fewer sales are too few to guess from
            days = int(left / (sold[p.id] / span))
            if days <= 14:
                ending.append(dict(product=p, days=days, buy=math.ceil(sold[p.id] / span * 30 - left)))
        quiet_since = last_sale.get(p.id) or (arrived[p.id].date() if p.id in arrived else day)
        expired = p.expires and p.expires < day                          # must not be sold; the Today list shows it
        if p.stock > 0 and p.cost > 0 and not expired and (day - quiet_since).days >= 60:
            slow.append(dict(product=p, value=round(p.stock * p.cost, 2)))
    return sorted(ending, key=lambda r: r["days"]), sorted(slow, key=lambda r: -r["value"])


def money_guide(orders, cash, this_month, last_month):
    """What to do next, by fixed rules from the shop's own records: [title, answer, reason, button, page, its arguments, good or bad]."""
    rows = []

    def add(title, answer, reason, button, page, good=True, **args):
        rows.append(dict(title=title, answer=answer, reason=reason, button=button, page=page, good=good, args=args))

    bills = coming_bills()
    safe = round(cash["cash"] - sum(bills.values()), 2)
    parts = ", ".join(f"{tk(amount)} for {name}" for name, amount in bills.items())
    reason = f"{tk(cash['cash'])} in cash, minus what you must pay in the next 30 days: {parts}." if bills else "Your cash. No bills are recorded for the next 30 days."
    if safe >= 0:
        add("Safe to spend", tk(safe), reason, "See your cash", "cash")
    else:
        add("Not enough for your bills", f"{tk(-safe)} short", reason + " Collect what customers owe you first.", "Collections", "collections", False)

    month = last_month if last_month["sales"] else this_month            # a full month is a better guide
    need, kept = break_even(month)
    when = "last month" if month is last_month else "this month so far"
    if need is not None:
        done = this_month["sales"] >= need
        add("Sales that cover your costs", f"{tk(need)} a month", f"From {when}: you keep {kept:.0f}% of each sale, and that must pay rent, bills and advertising. "
            f"This month you sold {tk(this_month['sales'])}, " + ("so they are covered." if done else f"so {tk(need - this_month['sales'])} more is needed."),
            "See your costs", "profit", done)
    elif kept is not None:
        add("Sales that cover your costs", "Not possible yet", f"From {when}: a sale costs you more than it earns, even before rent. Raise prices or lower costs.",
            "Check your prices", "profit", False)
    else:
        add("Sales that cover your costs", "Not enough records", "Make some orders and add your rent and bills first.", "Add expenses", "expenses")

    goal, profit = g.user.profit_goal or 0, this_month["profit"]
    if goal:
        end = (today().replace(day=1) + timedelta(days=32)).replace(day=1)
        left = (end - today()).days - 1
        add("Your profit goal", f"{max(profit / goal * 100, 0):.0f}% of {tk(goal)}", f"{tk(profit)} so far this month, with {many(left, 'day')} left.",
            "Change the goal", "settings_page", profit >= goal)
    else:
        add("Your profit goal", "Not set", "Choose what you want to earn each month, and see here how close you are.", "Set a goal", "settings_page")

    ending, slow = stock_advice(orders)
    if ending:
        first = ending[0]
        add("Buy again soon", f"{first['product'].label}: " + ("sold out" if not first["days"] else f"about {many(first['days'], 'day')} left"),
            f"At the present speed, {first['buy']} more would last a month." + (f" {many(len(ending) - 1, 'other product')} will also run out within 14 days." if len(ending) > 1 else ""),
            "Buy stock", "purchases", False)
    if slow:
        names = ", ".join(r["product"].label for r in slow[:3])
        add("Money in slow stock", tk(sum(r["value"] for r in slow)), f"Nobody bought these for 60 days: {names}{' and more' if len(slow) > 3 else ''}. A discount could free this money.",
            "Try a discount", "profit", False, pid=slow[0]["product"].id, discount=10)
    return rows
