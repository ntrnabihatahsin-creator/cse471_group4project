"""Tests of F07. Run them with:  python -m pytest module3/f07_collections"""
from datetime import timedelta

from app import app, db
from common.core import today
from common.models import Order
from common.testing import last, needs, order, pay


pytestmark = needs("f07_collections")


@needs("f02_payments")
def test_whatsapp_reminder_is_prepared_and_remembered(shop):
    from urllib.parse import unquote
    o = order(shop)
    assert "No reminder yet" in shop.get("/collections").text
    link = shop.post(f"/orders/{o.id}/remind", data=dict(part=0, how="whatsapp")).location
    assert link.startswith("https://wa.me/8801711111111?text=") and "Please pay by" in unquote(link)
    assert shop.post(f"/orders/{o.id}/remind", data=dict(part=0)).status_code == 204              # copied on the same day
    assert (last(Order, shop).reminded_on, last(Order, shop).reminders) == (today(), 1)
    last(Order, shop).promised = today() - timedelta(days=3)
    db.session.commit()
    page = shop.get("/collections").text
    assert "Last reminder: today" in page and "was due on" in page and "Please pay by" not in page
    pay(shop, "PAIDINFULL", 1000)
    shop.post(f"/orders/{o.id}/remind", data=dict(part=0, how="whatsapp"))
    assert "Nothing is due on that order any more." in shop.get("/collections").text


@needs("f02_payments")
def test_a_moved_promise_is_counted_and_stays_in_the_history(shop):
    o = order(shop, promised=today().isoformat())
    for days in (3, 9):
        shop.post(f"/orders/{o.id}/promise", data=dict(promised=(today() + timedelta(days=days)).isoformat()))
    shop.post(f"/orders/{o.id}/promise", data=dict(promised="2020-01-01"))                       # refused
    assert last(Order, shop).promised == today() + timedelta(days=9)
    assert "promise moved 2 times" in shop.get("/collections").text
    assert shop.get(f"/orders/{o.id}").text.count("promised date:") == 2
    other = app.test_client()
    other.post("/register", data=dict(shop="Other", email=f"promise{shop.uid}@test.example", password="password1"))
    assert other.post(f"/orders/{o.id}/remind", data=dict(part=0)).status_code == 404
    assert other.post(f"/orders/{o.id}/payment", data=dict(amount="1")).status_code == 404


def test_reminder_in_bangla_english_or_both(shop):
    from urllib.parse import unquote
    o = order(shop)
    bangla, english = "আপনার অর্ডার " + o.code, "is due for order " + o.code
    send = lambda: unquote(shop.post(f"/orders/{o.id}/remind", data=dict(part="0", how="whatsapp")).location)
    page, message = shop.get("/collections").text, send()             # both, until the owner chooses
    assert bangla in page and english in page and message.index(bangla) < message.index(english)
    for language, there, missing in (("bn", bangla, english), ("en", english, bangla), ("both", english, "nothing"), ("xx", bangla, "nothing")):
        page, message = shop.get(f"/collections?lang={language}").text, send()
        assert there in page and there in message and missing not in page and missing not in message
