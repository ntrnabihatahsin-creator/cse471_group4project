"""Tests of F04. Run them with:  python -m pytest module2/f04_fulfilment"""
from common.models import Customer, Order, Payment, Product
from common.testing import deliver, last, needs, order, pay, status


pytestmark = needs("f04_fulfilment")


@needs("f02_payments", "f09_cash")
def test_return_restores_stock_and_plans_the_refund(shop):
    o = order(shop, advance="300")
    pay(shop, "RET1234567", 300)
    o = deliver(shop, o)
    o = status(shop, o, "returned", resellable="on", reason="size")
    assert last(Product, shop).stock == 10 and o.held == 0
    refund = [p for p in o.payments if p.direction == "out"][0]
    assert (refund.amount, refund.status) == (300, "pending")
    shop.post(f"/refunds/{refund.id}/paid")
    assert last(Order, shop).refunded == 300
    assert last(Customer, shop).returns == 1


def test_damaged_return_does_not_restore_stock(shop):
    o = deliver(shop, order(shop), "1000")
    status(shop, o, "returned", reason="broken")
    assert last(Product, shop).stock == 8


def test_cannot_sell_more_than_available(shop):
    status(shop, order(shop, qty=8), "confirmed")
    assert status(shop, order(shop, qty=3), "confirmed").status == "new"


def test_order_cannot_skip_steps(shop):
    assert status(shop, order(shop), "delivered").status == "new"
    assert status(shop, order(shop), "anything").status == "new"


def confirm(shop, p, **more):
    return shop.post(f"/payments/{p.id}/confirm", data=dict(dict(checked="on"), **more), follow_redirects=True).text


@needs("f05_matching")
def test_dispatching_warns_about_an_unconfirmed_payment(shop):
    o = order(shop)
    pay(shop, "WAIT123456", 1000, "buyer")
    for new in ("confirmed", "packed"):
        status(shop, o, new)
    assert "before you send the goods" in shop.get(f"/orders/{o.id}").text
    confirm(shop, last(Payment, shop))
    assert "before you send the goods" not in shop.get(f"/orders/{o.id}").text
