"""F12 rules: the figures of a period, advice from them, and the chart."""
from flask import g

from common.core import many, month_bounds, previous_month, tk, today
from common.rules import all_orders
from module3.f08_profit.rules import low_margins, profit_figures
from module3.f09_cash.rules import cash_movements
from module3.f11_expenses.rules import vat_figures


def report_figures(start, end):
    """All figures of one period. Each stays separate: profit, cash and dues are never added together."""
    figures = profit_figures(start, end)
    moves = [m for m in cash_movements() if start <= m["day"] < end]

    def cash(*kinds):
        return round(sum(m["amount"] for m in moves if m["kind"] in kinds), 2)

    vat = vat_figures(start, end)["payable"]
    return dict(figures, moves=moves, vat=vat, after_vat=round(figures["profit"] - vat, 2), cash=cash("Customer payment", "Courier settlement"),
                expenses=-cash("Expense"), suppliers=-cash("Supplier payment"), refunds=-cash("Refund"),
                outstanding=round(sum(o.due for o in figures["orders"]), 2))


def insights(now_, before, name_before):
    """Plain sentences made from the figures by fixed rules. No customer names are used."""
    names = dict(cost="product cost", courier="courier fees", packaging="packaging", wallet="wallet fees",
                 ads="advertising", other="other running costs", returns="losses on returns")
    tips = []
    if before["profit"] and now_["profit"] != before["profit"]:
        change = (now_["profit"] - before["profit"]) / abs(before["profit"]) * 100
        fell = change < 0
        # money moved by each cause: lower sales and higher costs both reduce profit
        causes = {"sales " + ("fell" if fell else "rose"): now_["sales"] - before["sales"]}
        for name, label in names.items():
            causes[f"{label} {'rose' if fell else 'fell'}"] = before["costs"][name] - now_["costs"][name]
        reason, size = (min if fell else max)(causes.items(), key=lambda c: c[1])
        because = f", mainly because {reason} by {tk(abs(size))}" if (size < 0) == fell and size else ""
        tips.append((f"Estimated profit {'fell' if fell else 'rose'} {abs(change):.0f}% against {name_before}{because}.",
                     [r["order"] for r in sorted(now_["rows"], key=lambda r: r["profit"])[:3]]))
    if now_["outstanding"] > 0:
        waiting = sorted((o for o in now_["orders"] if o.due), key=lambda o: -o.due)
        tips.append((f"{tk(now_['outstanding'])} is still unpaid on {many(len(waiting), 'order')} of this period.", waiting[:3]))
    returned = [r["order"] for r in now_["rows"] if not r["order"].active]
    if now_["costs"]["returns"]:
        tips.append((f"{many(len(returned), 'returned order')} cost you {tk(now_['costs']['returns'])}. Ask for an advance to lower the risk.", returned[:3]))
    losing = [r["order"] for r in now_["rows"] if r["profit"] < 0 and r["order"].active]
    if losing:
        tips.append((f"{many(len(losing), 'order')} made an estimated loss.", losing[:3]))
    for product, price in low_margins():
        tips.append((f"{product.label} earns less than your {g.user.target_margin:g}% target margin. Raise the price to {tk(price)} to reach it.", []))
    return tips[:6]


def trend(months=6):
    """Sales and cash received for the last months, for the chart."""
    rows, start = [], today().replace(day=1)
    for _ in range(months):
        rows.insert(0, dict(start=start, name=f"{start:%b %Y}", sales=0, cash=0))
        start = month_bounds(previous_month(start))[0]
    by_month = {r["start"]: r for r in rows}
    for order in all_orders():
        if order.active and order.created.date().replace(day=1) in by_month:
            by_month[order.created.date().replace(day=1)]["sales"] += order.total
    for move in cash_movements():
        if move["kind"] in ("Customer payment", "Courier settlement") and move["day"].replace(day=1) in by_month:
            by_month[move["day"].replace(day=1)]["cash"] += move["amount"]
    return rows
