"""Tests of F08. Run them with:  python -m pytest module3/f08_profit"""
import pytest

from app import db
from common.core import today
from common.models import Product, User
from common.testing import needs, order, spend, status


@needs("f01_orders", "f03_inventory")
def test_free_product_with_a_delivery_charge_stays_in_the_profit(shop):
    shop.post("/inventory", data=dict(sku="G1", name="Free Gift", cost="50", price="0", stock="5", low="1"))
    gift = Product.query.filter_by(user_id=shop.uid, sku="G1").first()
    shop.post("/orders/new", data=dict(act="save", name="Ayesha", phone="01711111111", product=gift.id, qty=1, delivery="123"))
    page = shop.get("/profit").text
    assert page.count("৳123.00") >= 2                                 # once by order, once by product


def month_profit(shop):
    from flask import g
    from common.core import month_bounds
    from module3.f08_profit.rules import profit_figures
    db.session.expire_all()
    g.user = db.session.get(User, shop.uid)
    return profit_figures(*month_bounds())


@needs("f01_orders", "f10_today")
def test_rent_and_unpaid_bills_lower_the_profit_by_order_value(shop):
    small, big = order(shop, qty=1), order(shop, qty=3)               # sales 500 and 1500, cost 300 and 900
    spend(shop, "Rent", "100")
    spend(shop, "Salary", "60", kind="due", on=today().isoformat())
    spend(shop, "Advertising", "40")
    spend(shop, "VAT", "70", kind="vat")                              # VAT is kept apart
    month = month_profit(shop)
    assert (month["sales"], month["costs"]["other"], month["costs"]["ads"], month["profit"]) == (2000, 160, 40, 600)
    assert {r["order"].id: r["other"] for r in month["rows"]} == {small.id: 40, big.id: 120}
    pages = [shop.get(page).text for page in ("/dashboard", "/profit", "/reports", "/reports/records?figure=profit")]
    assert all("৳600.00" in page for page in pages)
    assert "৳450.00" in shop.get(f"/orders/{big.id}").text            # 1500 - 900 - 120 - 30


@needs("f01_orders", "f11_expenses")
def test_sharing_rent_never_loses_a_poisha(shop):
    for _ in range(3):
        order(shop, qty=1)                                            # each earns 200
    spend(shop, "Rent", "100")
    month = month_profit(shop)
    assert [r["other"] for r in month["rows"]] == [33.33, 33.33, 33.34]
    assert month["costs"]["other"] == 100 and month["profit"] == 500 == round(sum(r["profit"] for r in month["rows"]), 2)


@needs("f12_reports")
def test_rent_without_any_sale_is_a_loss(shop):
    spend(shop, "Rent", "500")
    assert month_profit(shop)["profit"] == -500
    records = shop.get("/reports/records?figure=profit").text
    assert "Running costs without a sale" in records and "behind -৳500.00" in records
    assert "-500" in shop.get("/reports/export").text


@needs("f01_orders", "f03_inventory", "f11_expenses")
def test_a_cost_for_a_product_nobody_bought_is_not_lost(shop):
    shop.post("/inventory", data=dict(sku="N1", name="Unsold", cost="10", price="100", stock="5", low="1"))
    unsold = Product.query.filter_by(user_id=shop.uid, sku="N1").first()
    order(shop, qty=1)                                                # earns 200
    spend(shop, "Photography", "30", product=unsold.id)
    month = month_profit(shop)
    assert month["left"]["other"] == 30 and month["profit"] == 170


@needs("f01_orders", "f11_expenses")
def test_packaging_is_not_counted_twice(shop):
    o = order(shop, qty=1)                                            # earns 200
    shop.post(f"/orders/{o.id}/edit", data=dict(act="terms", packaging="20"))
    spend(shop, "Packaging materials", "50")                          # 20 of it is already on the order
    month = month_profit(shop)
    assert (month["costs"]["packaging"], month["costs"]["other"], month["profit"]) == (20, 30, 150)


@needs("f04_fulfilment", "f12_reports")
@pytest.mark.parametrize("resellable, loss", [("on", 130), ("", 730)])
def test_a_return_costs_its_courier_and_goods_that_cannot_be_sold(shop, resellable, loss):
    o = order(shop)                                                   # 2 pieces, cost 600
    for new in ("confirmed", "packed"):
        status(shop, o, new)
    status(shop, o, "dispatched", courier="Pathao", cod="1000")
    assert "Courier fee you paid" in shop.get(f"/orders/{o.id}").text
    o = status(shop, o, "returned", fee="130", resellable=resellable)
    month = month_profit(shop)
    assert o.courier_fee == 130 and month["costs"]["returns"] == loss and (month["sales"], month["profit"]) == (0, -loss)
    assert "Lost on this return" in shop.get(f"/orders/{o.id}").text
    assert "1 returned order cost you" in shop.get("/reports").text


@needs("f01_orders", "f03_inventory", "f12_reports")
def test_a_low_margin_comes_with_the_price_that_fixes_it(shop):
    shop.post("/settings", data=dict(shop="Test", wallet_fee_pct="0", target_margin="50"))
    assert "Raise it to ৳600.00" in shop.get("/profit").text          # cost 300, so 600 leaves half
    order(shop)
    assert "Raise the price to ৳600.00" in shop.get("/reports").text
    shop.post(f"/inventory/{shop.pid}", data=dict(act="edit", sku="A1", name="Red Kurti", cost="300", price="600", low="3"))
    assert "Every product reaches your 50% target margin" in shop.get("/profit").text
