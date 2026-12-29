"""F11 rules: VAT, and monthly bills that come back."""
from calendar import monthrange
from datetime import timedelta

from flask import g

from common.core import db, q, today
from common.models import Expense, Order, User
from common.rules import all_expenses, all_orders


HIGHEST_VAT = 15                                                 # the usual VAT % in Bangladesh, and the highest


def vat_inside(amount, rate):
    """The VAT part of a price that already includes it: 1150 at 15% has 150."""
    return round(amount * rate / (100 + rate), 2) if rate else 0


def order_vat(order):
    """Uses the rate saved on the order. Only an order from a very old backup has none."""
    rate = g.user.vat_rate if order.vat_rate is None else order.vat_rate
    return vat_inside(order.total, rate or 0)


def vat_figures(start=None, end=None):
    """VAT inside the prices. With dates: the VAT of that period. Without: everything since the shop began, minus what was sent."""
    def between(day):
        return day and (start is None or start <= day < end)

    orders = [o for o in all_orders() if o.active and between(o.created.date())]
    expenses = [e for e in all_expenses() if between(e.cost_day)]
    figures = dict(
        rate=g.user.vat_rate or 0,
        charged=sum(order_vat(o) for o in orders),
        collected=sum(order_vat(o) * min(o.received / o.total, 1) for o in orders if o.total),
        input=sum(e.vat_input or 0 for e in expenses if e.kind in ("paid", "due")),
        adjusted=sum(e.amount for e in expenses if e.kind == "adjust"),
        remitted=sum(e.amount for e in expenses if e.kind == "vat"))
    figures["payable"] = figures["charged"] - figures["input"] + figures["adjusted"] - (figures["remitted"] if start is None else 0)
    return {name: round(value, 2) for name, value in figures.items()}


def vat_months():
    """The VAT of every month, oldest first. Money sent to the government pays the oldest month first.
    A month with more input VAT than sales VAT lowers the next one."""
    net, sent = {}, sum(e.amount for e in all_expenses() if e.kind == "vat")

    def add(day, amount):
        if day and amount:
            net[day.replace(day=1)] = net.get(day.replace(day=1), 0) + amount

    for o in all_orders():
        if o.active:
            add(o.created.date(), order_vat(o))
    for e in all_expenses():
        add(e.cost_day, e.amount if e.kind == "adjust" else -(e.vat_input or 0) if e.kind != "vat" else 0)
    rows, credit = [], 0
    for start in sorted(net):
        balance = round(net[start] + credit, 2)
        owed, credit = max(balance, 0), min(balance, 0)
        paid = min(owed, max(sent, 0))
        sent -= paid
        next_month = (start + timedelta(days=32)).replace(day=min(max(g.user.vat_day or 15, 1), 28))
        rows.append(dict(start=start, vat=owed, paid=round(paid, 2), left=round(owed - paid, 2), due_on=next_month))
    return rows


def vat_deadline():
    """The next VAT date, on the day of the month chosen in Settings."""
    day, due_day = today(), min(max(g.user.vat_day or 15, 1), 28)
    this_month = day.replace(day=due_day)
    return this_month if day <= this_month else (day.replace(day=1) + timedelta(days=32)).replace(day=due_day)


def keep_old_vat_rates():
    """Runs at every start. An order without a saved VAT rate gets the rate its shop has now, once."""
    rate = db.select(db.func.coalesce(User.vat_rate, 0)).where(User.id == Order.user_id).scalar_subquery()
    db.session.execute(db.update(Order).where(Order.vat_rate.is_(None)).values(vat_rate=rate).execution_options(synchronize_session=False))
    db.session.commit()


def next_month(day, wanted):
    """The same day one month later. A month without a 31st uses its last day."""
    first = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
    return first.replace(day=min(wanted, monthrange(first.year, first.month)[1]))


def roll_bills():
    """Make the next bill of every monthly cost, up to 31 days ahead. The newest bill carries the repeat, so each month is made once."""
    for bill in q(Expense).filter(Expense.repeat_day > 0).all():
        while True:
            wanted = bill.repeat_day
            next_on = next_month(bill.cost_day, wanted)
            if next_on > today() + timedelta(days=31):
                break
            taken = q(Expense).filter(Expense.id == bill.id, Expense.repeat_day > 0).update({"repeat_day": 0})
            if not taken:                                          # another page made it a moment ago
                break
            new = q(Expense).filter_by(category=bill.category, note=bill.note, due_on=next_on).first()
            if not new:
                new = Expense(user_id=g.user.id, kind="due", category=bill.category, note=bill.note, amount=bill.amount,
                              vat_input=bill.vat_input, product_id=bill.product_id, due_on=next_on)
                db.session.add(new)
            new.repeat_day = wanted
            db.session.flush()
            bill = new
    db.session.commit()
