"""Tests of F02. Run them with:  python -m pytest module1/f02_payments"""
from app import app, db
from common.models import Audit, Order, Payment, Proof, Purchase, Supplier, User
from common.testing import last, needs, order, order_pay, pay


@needs("f01_orders", "f05_matching")
def test_same_payment_twice_counts_once(shop):
    order(shop)
    pay(shop, "DUPL123456", 1000)
    assert "Already recorded" in pay(shop, "DUPL123456", 1000)
    assert "Already recorded" in pay(shop, "DUPLI23456", 1000)       # I read instead of 1
    assert last(Order, shop).received == 1000


@needs("f01_orders", "f05_matching")
def test_buyer_proof_waits_for_the_wallet_record(shop):
    order(shop, advance="300")
    pay(shop, "BUY1234567", 300, "buyer")
    assert last(Order, shop).received == 0 and last(Proof, shop).result == "Not confirmed yet"
    pay(shop, "BUY1234567", 300)
    assert last(Order, shop).received == 300
    assert {p.result for p in Proof.query.filter_by(user_id=shop.uid)} == {"Confirmed"}


@needs("f01_orders", "f05_matching")
def test_edited_amount_and_reused_proof_are_found(shop):
    order(shop)
    pay(shop, "EDT1234567", 900, "buyer")
    pay(shop, "EDT1234567", 90)
    assert last(Payment, shop).amount == 90
    assert Proof.query.filter_by(user_id=shop.uid, source="buyer").first().result == "Amount differs"
    pay(shop, "EDT1234567", 90, "buyer")
    assert last(Proof, shop).result == "ID already used"
    page = shop.get("/reconcile").text
    assert "Amount differs" in page and "ID already used" in page


@needs("f01_orders", "f05_matching")
def test_misread_screenshot_id_still_finds_the_wallet_record(shop):
    order(shop)
    pay(shop, "ABS1234567", 1000, "buyer")                           # the screenshot was read with S instead of 5
    pay(shop, "AB51234567", 1000)
    assert Payment.query.filter_by(user_id=shop.uid).count() == 1
    assert last(Payment, shop).txn_id == "AB51234567" and last(Order, shop).received == 1000
    pay(shop, "ABS1234567", 990)                                     # another amount is another payment
    assert Payment.query.filter_by(user_id=shop.uid).count() == 2


@needs("f01_orders")
def test_cash_counts_without_an_id(shop):
    order(shop)
    pay(shop, "", 1000, provider="Cash", text="")
    pay(shop, "", 1000, provider="Cash", text="", sender="")
    assert Payment.query.filter_by(user_id=shop.uid, verified=True).count() == 2


@needs("f06_suppliers")
def test_page_bar_waits_for_unsaved_work(shop):
    """With payments or a receipt still to save, there are no page links that would throw them away."""
    mill = Supplier(user_id=shop.uid, name="Mill")
    db.session.add(mill)
    db.session.flush()
    db.session.add_all([Payment(user_id=shop.uid, txn_id=f"OLD{n}", amount=10) for n in range(30)])
    db.session.add_all([Purchase(user_id=shop.uid, supplier_id=mill.id) for n in range(30)])
    db.session.commit()
    bar, wait = '<nav class="pager"', "to see older"
    for page in ("/payments", "/purchases"):
        text = shop.get(page).text
        assert bar in text and wait not in text, page
    read = shop.post("/payments/read", data=dict(source="merchant", text="You have received Tk 700.00 from 01711111111. TrxID KEEP12345A at 22/12/2026 14:30")).text
    assert "KEEP12345A" in read and wait in read and bar not in read
    failed = shop.post("/payments/save", data=dict(source="merchant", txn_id="KEEP12345A", amount="0", provider="bKash", sender="", paid_at="", text="")).text
    assert "KEEP12345A" in failed and wait in failed and bar not in failed          # a payment that could not be saved
    receipt = shop.post("/purchases", data=dict(text="Red Kurti 10 x 350 = 3500\nTotal 3500")).text
    assert "Receipt read" in receipt and wait in receipt and bar not in receipt
    empty = shop.post("/purchases", data=dict(text="")).text                        # nothing read, nothing to keep
    assert bar in empty and wait not in empty


def test_refused_payment_keeps_its_date(shop):
    """Losing the date would save the corrected payment with today's date."""
    row = dict(source="merchant", txn_id="", amount="01711111111", provider="Cash", sender="", paid_at="2026-12-01T10:30", text="")
    page = shop.post("/payments/save", data=row).text
    assert "Amount is not a usable number" in page and 'value="2026-12-01T10:30"' in page
    shop.post("/payments/save", data=dict(row, amount="500"))
    assert last(Payment, shop).paid_at.isoformat() == "2026-12-01T10:30:00"
    assert shop.post("/payments/save", data=dict(row, amount="500", paid_at="not a date")).status_code == 200


@needs("f01_orders", "f06_suppliers")
def test_images_are_read_online_and_the_owner_is_told(shop):
    assert db.session.get(User, shop.uid).cloud_ocr is True
    assert "screenshots online" not in app.test_client().get("/register").text
    for page in ("/payments", "/orders/new", "/purchases"):
        assert "Images are sent to OCR.space" in shop.get(page).text
    shop.post("/settings", data=dict(shop="Test"))                    # turned off in Settings
    db.session.expire_all()
    assert db.session.get(User, shop.uid).cloud_ocr is False and "Images are sent to OCR.space" not in shop.get("/payments").text


@needs("f01_orders", "f10_today")
def test_payment_from_the_order_page_belongs_to_that_order(shop):
    first, second = order(shop), order(shop)                          # same customer, same amount: only the owner knows which one
    assert "Add a payment to this order" in shop.get(f"/orders/{first.id}").text
    assert "Type the transaction ID" in order_pay(shop, first, amount="400")
    assert "৳600.00 due now" in order_pay(shop, first, amount="400", txn_id="FROMORDER1")
    assert last(Payment, shop).order_id == first.id and db.session.get(Order, second.id).due == 1000
    assert "already belongs to " + first.code in order_pay(shop, second, amount="400", txn_id="FROMORDER1")
    assert "more than the" in order_pay(shop, first, amount="700", txn_id="FROMORDER2")
    assert Payment.query.filter_by(user_id=shop.uid).count() == 1     # the refused ones left nothing behind
    order_pay(shop, first, amount="600", provider="Cash", source="buyer")         # cash in hand needs no ID
    db.session.expire_all()
    assert db.session.get(Order, first.id).due == 0
    assert "Add a payment to this order" not in shop.get(f"/orders/{first.id}").text


@needs("f01_orders")
def test_customers_proof_from_the_order_page_still_waits(shop):
    o = order(shop)
    order_pay(shop, o, amount="1000", txn_id="PROOFORDER", source="buyer")
    assert (last(Order, shop).due, last(Order, shop).pending) == (1000, 1000)
    pay(shop, "PROOFORDER", 1000)                                     # now my own wallet shows it
    assert last(Order, shop).due == 0


def test_warning_when_a_customers_screen_is_called_my_own_record(shop):
    screen = "bKash Send Money Successful Amount 500.00 To 01700005054 Transaction ID ABC1234567"
    mine_ = "You have received Tk 700.00 from 01711111111. TrxID KEEP12345A at 22/12/2026 14:30"
    read = lambda source, text: shop.post("/payments/read", data=dict(source=source, text=text)).text
    assert "not your own wallet" in read("merchant", screen) and "not your own wallet" not in read("buyer", screen)
    assert "from <b>your own wallet" in read("buyer", mine_) and "This looks like" not in read("merchant", mine_)


def confirm(shop, p, **more):
    return shop.post(f"/payments/{p.id}/confirm", data=dict(dict(checked="on"), **more), follow_redirects=True).text


@needs("f01_orders", "f10_today")
def test_a_matched_proof_counts_only_after_the_owner_confirms_it(shop):
    o = order(shop)
    pay(shop, "HAND123456", 1000, "buyer", sender="01999999999")
    p = last(Payment, shop)
    assert "Needs review (1)" in shop.get("/proofs").text and "HAND123456" in shop.get("/proofs?show=review").text
    page = shop.post(f"/reconcile/payment/{p.id}/match", data=dict(order=o.id), follow_redirects=True).text
    assert "not confirmed yet" in page and "Confirm payment" in page and last(Order, shop).due == 1000
    assert "tick the box" in confirm(shop, p, checked="") and not last(Payment, shop).verified
    assert "0.00 due now" in confirm(shop, p)
    assert last(Order, shop).due == 0 and last(Proof, shop).result == "Confirmed"
    assert "Needs review (0)" in shop.get("/proofs").text
    assert Audit.query.filter_by(user_id=shop.uid, action="payment.confirm").count() == 1
    assert "Already recorded" in pay(shop, "HAND123456", 1000) and last(Order, shop).received == 1000
    assert "Already recorded" in pay(shop, "HAND1234S6", 1000) and last(Order, shop).received == 1000      # 5 read as S


@needs("f01_orders", "f10_today")
def test_a_proof_without_an_id_gets_it_or_joins_the_wallet_record(shop):
    o = order(shop)
    pay(shop, "", 400, "buyer", sender="")
    p = last(Payment, shop)
    assert last(Proof, shop).result == "No transaction ID" and "Type the transaction ID" in confirm(shop, p)
    shop.post(f"/reconcile/payment/{p.id}/match", data=dict(order=o.id))
    pay(shop, "REAL123456", 400, sender="")                          # the wallet record is saved on its own
    record = last(Payment, shop)
    assert record.id != p.id and "Joined with your wallet record" in confirm(shop, p, txn_id="real123456")
    db.session.expire_all()
    assert p.status == "rejected" and record.order_id == o.id and last(Order, shop).received == 400
    assert {x.result for x in Proof.query.filter_by(user_id=shop.uid)} == {"Confirmed"}
    pay(shop, "", 90, "buyer", sender="")
    assert "not \u09f390.00" in confirm(shop, last(Payment, shop), txn_id="REAL123456")          # another amount is never joined
    confirm(shop, last(Payment, shop), txn_id="OTHER12345")
    assert last(Payment, shop).verified and last(Payment, shop).txn_id == "OTHER12345"


@needs("f01_orders", "f10_today")
def test_confirming_more_than_the_due_needs_a_second_tick(shop):
    o = order(shop)
    for txn, source in (("FIRST12345", "buyer"), ("SECOND1234", "merchant")):
        pay(shop, txn, 1000, source, sender="")
        shop.post(f"/reconcile/payment/{last(Payment, shop).id}/match", data=dict(order=o.id))
    first = Payment.query.filter_by(user_id=shop.uid, txn_id="FIRST12345").one()
    assert "overpayment box" in confirm(shop, first) and last(Order, shop).paid == 1000
    confirm(shop, first, over="on")
    assert last(Order, shop).paid == 2000


@needs("f01_orders", "f10_today")
def test_a_rejected_proof_that_comes_back_is_not_trusted(shop):
    order(shop)
    pay(shop, "FAKE123456", 1000, "buyer")
    old = last(Payment, shop)
    shop.post(f"/payments/{old.id}/reject")
    assert last(Proof, shop).result == "Rejected" and "Needs review (0)" in shop.get("/proofs").text
    assert "You rejected this ID before" in pay(shop, "FAKE123456", 1000, "buyer")
    new = last(Payment, shop)
    assert new.id != old.id and new.order_id is None and last(Proof, shop).result == "ID already used"
    assert "Another payment has that" in shop.post(f"/payments/{old.id}/restore", follow_redirects=True).text
    shop.post(f"/payments/{new.id}/reject")
    assert "is back" in shop.post(f"/payments/{old.id}/restore", follow_redirects=True).text
    db.session.expire_all()
    assert old.status == "confirmed" and not old.verified


@needs("f01_orders", "f10_today")
def test_received_money_cannot_change_quietly(shop):
    o = order(shop)
    pay(shop, "SAFE123456", 1000)
    p = last(Payment, shop)
    fields = dict(txn_id="SAFE123456", amount="1000", provider="Nagad", sender="")
    shop.post(f"/payments/{p.id}/edit", data=fields)
    assert last(Payment, shop).verified and last(Payment, shop).provider == "Nagad"               # the wallet name is harmless
    shop.post(f"/payments/{p.id}/edit", data=dict(fields, txn_id="SAFE999999"))
    assert not last(Payment, shop).verified and last(Order, shop).due == 1000
    confirm(shop, p)
    shop.post(f"/orders/{o.id}/refund", data=dict(amount="300", note="x"))
    for address in (f"/payments/{p.id}/reject", f"/reconcile/payment/{p.id}/undo"):
        assert "has a refund that needs this money" in shop.post(address, follow_redirects=True).text
    assert last(Order, shop).received == 1000


def test_impossible_payment_values_are_refused(shop):
    form = dict(source="merchant", txn_id="GOOD123456", amount="10", provider="bKash", sender="", paid_at="", text="")
    for wrong in (dict(txn_id="??"), dict(txn_id="AB"), dict(paid_at="2099-01-01T10:00")):
        shop.post("/payments/save", data=dict(form, **wrong))
    assert Payment.query.filter_by(user_id=shop.uid).count() == 0


def test_another_shop_cannot_confirm_my_payment(shop):
    pay(shop, "MINE123456", 100, "buyer")
    p, thief = last(Payment, shop), app.test_client()
    thief.post("/register", data=dict(shop="Other", email="thief-confirm@test.example", password="password1"))
    for act in ("confirm", "restore"):
        assert thief.post(f"/payments/{p.id}/{act}", data=dict(checked="on")).status_code == 404
    assert not last(Payment, shop).verified
