"""Tests of F05. Run them with:  python -m pytest module2/f05_matching"""
from common.models import Order, Payment, Proof
from common.testing import last, needs, order, pay


pytestmark = needs("f05_matching")


@needs("f01_orders")
def test_overpayment_needs_a_tick_and_match_can_be_undone(shop):
    o = order(shop)
    pay(shop, "OVR1234567", 1500, sender="")
    p = last(Payment, shop)
    shop.post(f"/reconcile/payment/{p.id}/match", data=dict(order=o.id))
    assert last(Payment, shop).order_id is None
    shop.post(f"/reconcile/payment/{p.id}/match", data=dict(order=o.id, over="on"))
    assert last(Payment, shop).order_id == o.id
    shop.post(f"/reconcile/payment/{p.id}/undo")
    assert last(Payment, shop).order_id is None and last(Order, shop).due == 1000


@needs("f01_orders")
def test_unclear_payment_is_not_matched_by_itself(shop):
    order(shop), order(shop)                                        # two equal orders of one customer
    pay(shop, "TWO1234567", 1000)
    assert last(Payment, shop).order_id is None


@needs("f10_today")
def test_closed_issue_stays_closed(shop):
    pay(shop, "CLS1234567", 50, sender="")
    p = last(Payment, shop)
    shop.post("/discrepancies", data=dict(key=f"noorder-{p.id}", note="gift", decision="close"))
    assert "is not linked to any order" not in shop.get("/today").text


@needs("f01_orders")
def test_two_orders_with_the_same_amount_are_never_guessed(shop):
    order(shop), order(shop)
    pay(shop, "SAMEAMOUNT", 1000)
    p = last(Payment, shop)
    page = shop.get(f"/reconcile/payment/{p.id}").text
    assert p.order_id is None and "Compare:" in page


@needs("f01_orders")
def test_below_half_is_no_clear_match_and_a_match_opens_the_next(shop):
    o = order(shop, qty=4)                                            # 2000 due
    for n in range(3):
        pay(shop, f"UNKNOWN{n}XY", 100 + n, sender="01999999999")     # a small part, from another phone: 25%
    old, middle, new = Payment.query.filter_by(user_id=shop.uid).order_by(Payment.id).all()
    assert "No clear match" in shop.get("/reconcile?status=unmatched").text
    page = shop.get(f"/reconcile/payment/{new.id}").text
    assert "No clear match" in page and "3 payments without an order" in page and f"/reconcile/payment/{middle.id}" in page
    assert 'selected' not in page.split('id="order"')[1].split("</select>")[0]                # nothing is chosen for the owner
    match = lambda p: shop.post(f"/reconcile/payment/{p.id}/match", data=dict(order=o.id)).location
    assert match(new) == f"/reconcile/payment/{middle.id}" and match(middle) == f"/reconcile/payment/{old.id}"
    assert match(old) == "/reconcile" and last(Order, shop).due == 2000 - 303


def test_a_repeated_id_stays_in_review_until_the_owner_closes_it(shop):
    pay(shop, "TWICE12345", 500)
    pay(shop, "TWICE12345", 500, "buyer")
    pay(shop, "TWICE12345", 500, "buyer")
    proof = last(Proof, shop)
    assert proof.result == "ID already used" and "Needs review (1)" in shop.get("/proofs").text
    page = shop.get(f"/reconcile/payment/{proof.payment_id}").text
    assert "Mark as reviewed" in page
    shop.post("/discrepancies", data={"key": f"proof-{proof.id}", "decision": "close", "note": "Sent twice", "from": "payment"})
    assert "Needs review (0)" in shop.get("/proofs").text
