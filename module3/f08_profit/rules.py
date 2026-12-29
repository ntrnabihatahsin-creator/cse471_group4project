"""F08 rules: the cost and profit of every order, and prices that reach the target margin."""
import math

from flask import g

from common.core import q
from common.models import Order, Product
from common.rules import all_expenses


def shared_costs(orders, start, end):
    """Costs of the whole shop in the period, paid or still a bill: [shared by all orders, {product id: its own}]."""
    ads, other, packing = [0, {}], [0, {}], 0
    for e in all_expenses():
        if e.kind not in ("paid", "due"):                                # VAT sent to the government is not a cost here
            continue
        when, name = e.cost_day, (e.category or "").strip().lower()      # paying a bill later does not move its cost
        if not when or not start <= when < end:
            continue
        cost = ads if name == "advertising" else other
        if name.startswith("packag"):
            packing += e.amount
        elif e.product_id:
            cost[1][e.product_id] = cost[1].get(e.product_id, 0) + e.amount
        else:
            cost[0] += e.amount
    other[0] += max(packing - sum(o.packaging or 0 for o in orders), 0)  # the part already on orders is not counted twice
    return ads, other


def split_cost(cost, order, sales, product_sales):
    """One order's part of a shared cost, by order value. A cost for one product goes only to its orders."""
    shared, own = cost
    part = shared * order.total / sales if sales else 0
    return round(part + sum(own.get(i.product_id, 0) * i.qty * i.price / product_sales[i.product_id]
                            for i in order.items if product_sales[i.product_id]), 2)


def return_loss(order):
    """A returned order sells nothing, but its courier and packaging are lost. So are goods that cannot be sold again."""
    cost = 0 if order.resellable else sum(i.qty * i.cost for i in order.items)
    row = dict(order=order, sales=0, cost=cost, courier=order.courier_fee or 0, packaging=order.packaging or 0, wallet=0, ads=0, other=0)
    row["profit"] = -round(row["cost"] + row["courier"] + row["packaging"], 2)
    return row


def profit_rows(orders, start, end):
    """(estimated profit of each order with every cost, shared costs that no order could carry)."""
    active = [o for o in orders if o.active]
    ads, other = shared_costs(orders, start, end)
    sales, product_sales, rows = sum(o.total for o in active), {}, []
    for o in active:
        for i in o.items:
            product_sales[i.product_id] = product_sales.get(i.product_id, 0) + i.qty * i.price
    for o in orders:
        if o.status == "returned":
            rows.append(return_loss(o))
        if not o.active:
            continue
        wallet = sum(p.amount for p in o.payments if p.direction == "in" and p.status == "confirmed" and p.verified
                     and p.provider not in ("COD", "Cash")) * (g.user.wallet_fee_pct or 0) / 100
        row = dict(order=o, sales=o.total, cost=sum(i.qty * i.cost for i in o.items), courier=o.courier_fee or 0,
                   packaging=o.packaging or 0, wallet=round(wallet, 2),
                   ads=split_cost(ads, o, sales, product_sales), other=split_cost(other, o, sales, product_sales))
        row["profit"] = round(o.total - sum(row[name] for name in ("cost", "courier", "packaging", "wallet", "ads", "other")), 2)
        rows.append(row)
    # rent in a month without sales, or advertising for a product that nobody bought, still costs money
    left = {name: round((0 if sales else cost[0]) + sum(v for pid, v in cost[1].items() if not product_sales.get(pid)), 2)
            for name, cost in (("ads", ads), ("other", other))}
    sold = [r for r in rows if r["order"].active]
    for name, cost in (("ads", ads), ("other", other)):                  # 100 / 3 is 33.33, so the last order takes the missing 0.01
        gap = round(cost[0] + sum(cost[1].values()) - left[name] - sum(r[name] for r in sold), 2)
        if sold and gap:
            sold[-1][name], sold[-1]["profit"] = round(sold[-1][name] + gap, 2), round(sold[-1]["profit"] - gap, 2)
    return rows, left


def profit_figures(start, end):
    """Sales, every cost and the profit of one period. All pages read the profit from here."""
    orders = q(Order).filter(Order.created >= start, Order.created < end).order_by(Order.id).all()
    rows, left = profit_rows(orders, start, end)
    sold = [r for r in rows if r["order"].active]
    costs = {name: round(sum(r[name] for r in sold) + left.get(name, 0), 2)
             for name in ("cost", "courier", "packaging", "wallet", "ads", "other")}
    costs["returns"] = round(sum(-r["profit"] for r in rows if not r["order"].active), 2)
    sales = round(sum(r["sales"] for r in sold), 2)
    return dict(orders=[r["order"] for r in sold], rows=rows, left=left, sales=sales, costs=costs,
                profit=round(sales - sum(costs.values()), 2))


def price_for(cost, margin):
    """The selling price that leaves this margin % after the wallet fee. None when no price can."""
    left = 1 - margin / 100 - (g.user.wallet_fee_pct or 0) / 100
    return cost / left if left > 0.01 else None


def low_margins():
    """Products priced below the target margin: [(product, the price that reaches it)]."""
    rows = [(p, price_for(p.cost, g.user.target_margin)) for p in q(Product).filter_by(active=True).order_by(Product.name) if p.price]
    return [(p, math.ceil(price)) for p, price in rows if price and p.price < price]
