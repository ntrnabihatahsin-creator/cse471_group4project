"""Tests of F09. Run them with:  python -m pytest module3/f09_cash"""
from common.models import Payment
from common.testing import deliver, needs, order


@needs("f04_fulfilment")
def test_courier_fee_and_paid_refund_leave_the_cash(shop):
    o = deliver(shop, order(shop), cod="1000")
    shop.post(f"/orders/{o.id}/settle", data=dict(fee="80"))
    assert "৳920.00" in shop.get("/cash").text                       # 1000 collected, minus the courier's 80
    shop.post(f"/orders/{o.id}/refund", data=dict(amount="100", note="Late delivery"))
    refund = Payment.query.filter_by(user_id=shop.uid, direction="out").one()
    assert refund.status == "pending" and "৳920.00" in shop.get("/cash").text      # it leaves the cash only when it is paid
    shop.post(f"/refunds/{refund.id}/paid")
    assert "৳820.00" in shop.get("/cash").text
