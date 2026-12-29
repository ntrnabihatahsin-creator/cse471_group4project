"""F08 Estimated profit and pricing. The profit formula is in rules.profit_figures()."""
from flask import g, render_template, request

from common.core import app, mine, month_bounds, owner, q, to_money
from common.loader import use
from common.models import Product
from module3.f08_profit.rules import low_margins, price_for, profit_figures


@app.route("/profit")
@owner
def profit():
    start, end = month_bounds(request.args.get("month"))
    figures, products = profit_figures(start, end), {}
    rows = figures["rows"][::-1]                                  # newest order first
    for row in rows:                                              # share each order's profit between its products
        goods, pieces = row["order"].goods, sum(item.qty for item in row["order"].items)
        for item in row["order"].items:
            share = item.qty * item.price / goods if goods else item.qty / pieces       # free products: share by quantity
            line = products.setdefault(item.product_id, dict(name=item.product.label, qty=0, sales=0, profit=0))
            line["qty"] += item.qty if row["order"].active else 0        # a returned piece was not sold
            line["sales"] += row["sales"] * share             # with its part of the discount and delivery charge
            line["profit"] += row["profit"] * share
    return render_template("profit.html", rows=rows, products=sorted(products.values(), key=lambda p: -p["profit"]),
                           month=f"{start:%Y-%m}", figures=figures, vat=use("f11_expenses", "vat_figures", lambda start, end: {"payable": 0})(start, end)["payable"], low=low_margins(), what=what_if(),
                           choices=q(Product).filter_by(active=True).order_by(Product.name).all())


def what_if():
    """Margin after a discount, and the price needed for a target margin."""
    if not request.args.get("pid"):
        return None
    product, fee = mine(Product, request.args["pid"]), (g.user.wallet_fee_pct or 0) / 100
    discount = min(to_money(request.args.get("discount"), "Discount"), 100)
    target = to_money(request.args.get("target"), "Target margin", blank=g.user.target_margin)
    price = product.price * (1 - discount / 100)
    earned = price - product.cost - price * fee
    return dict(product=product, discount=discount, target=target, price=price, profit=earned,
                margin=earned / price * 100 if price else None, suggested=price_for(product.cost, target))
