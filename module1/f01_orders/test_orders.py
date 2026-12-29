"""Tests of F01. Run them with:  python -m pytest module1/f01_orders"""
import pytest

from app import db
from common import apis
from common.core import today
from common.models import Customer, Order, Payment, User
from common.testing import deliver, last, needs, order, pay, Reply


@needs("f05_matching")
def test_installments_fill_the_earliest_first(shop):
    o = order(shop, parts="4", promised=today().isoformat())
    assert [a for _, a in o.schedule] == [250, 250, 250, 250]
    pay(shop, "INS1234567", 300)
    p = last(Payment, shop)
    shop.post(f"/reconcile/payment/{p.id}/match", data=dict(order=o.id))
    assert [a for _, a in last(Order, shop).schedule] == [200, 250, 250]


def test_google_forms_import(shop, monkeypatch):
    form = {"items": [{"title": t, "questionItem": {"question": {"questionId": i}}} for i, t in
                      [("n", "Your name"), ("p", "Mobile number"), ("a", "Address"), ("i", "Product"), ("q", "Quantity"), ("d", "Advance paid")]]}

    def row(rid, **answers):
        return {"responseId": rid, "answers": {k: {"textAnswers": {"answers": [{"value": v}]}} for k, v in answers.items()}}
    rows = {"responses": [row("r1", n="Mim", p="01722222222", i="Red Kurti", q="2", d="100"), row("r2", n="Bad", p="12", i="Red Kurti"),
                          row("r3", n="X", p="01733333333", i="Unknown thing", q="1")]}
    monkeypatch.setattr(apis, "google_headers", lambda scope: {})
    monkeypatch.setattr(apis.requests, "request", lambda m, url, **k: Reply(rows if url.endswith("responses") else form))
    shop.post("/settings", data=dict(shop="Test", google_form_id="https://docs.google.com/forms/d/1AbCdEfGhIjKlMnOpQrStUvWx/edit"))
    assert db.session.get(User, shop.uid, populate_existing=True).google_form_id == "1AbCdEfGhIjKlMnOpQrStUvWx"
    page = shop.get("/orders/import").text
    assert "Ready" in page and "No valid phone" in page and "not in your inventory" in page and "Show phone numbers</button>" in page
    for _ in range(2):                                              # importing twice adds the order once
        shop.post("/orders/import", data=dict(row=["r1", "r2", "r3"]))
    assert Order.query.filter_by(user_id=shop.uid).count() == 1
    assert (last(Order, shop).total, last(Order, shop).advance) == (1000, 100)


def test_refused_order_keeps_what_was_typed(shop):
    """An error must not empty the form, and must not save the customer without the order."""
    typed = dict(act="save", source="manual", name="Karima", phone="01755555555", address="House 9, Mirpur", advance="9999", terms="Advance + COD",
                 promised="2027-01-15", parts="3", product=[shop.pid, ""], qty=["2", ""])
    page = shop.post("/orders/new", data=typed).text
    assert "The advance cannot be more than the order total." in page
    for value in ("Karima", "01755555555", "House 9, Mirpur", "9999", "Advance + COD", "2027-01-15", "3", "2", "manual"):
        assert f'value="{value}"' in page, value
    chosen = page.split(f'<option value="{shop.pid}"')[1].split(">")[0]
    assert "selected" in chosen and "is not in your inventory" not in page
    assert not last(Order, shop) and not last(Customer, shop)
    typed.update(advance="100", qty=["2", "4"])                                     # a quantity without a product is not dropped
    page = shop.post("/orders/new", data=typed).text
    assert "Choose a product for every line" in page and 'value="4"' in page and not last(Order, shop)
    typed.update(qty=["2", ""])                                                     # corrected, and now it saves
    shop.post("/orders/new", data=typed)
    saved = last(Order, shop)
    assert (saved.total, saved.source, len(saved.installments)) == (1000, "manual", 3)
    read = shop.post("/orders/new", data=dict(act="read", chat="Phone: 01712345678\n2 x Green Hat")).text
    assert "is not in your inventory" in read and 'name="source" value="chat"' in read      # reading a chat works as before
    assert 'name="line_name" value="Green Hat"' in read
    refused = shop.post("/orders/new", data=dict(act="save", source="chat", phone="01712345678", product=["", ""], qty=["2", ""], line_name=["Green Hat", ""])).text
    assert "“Green Hat” is not in your inventory" in refused and 'name="source" value="chat"' in refused    # still named after an error


@needs("f10_today")
def test_changing_products_refuses_an_incomplete_line(shop):
    """A quantity without a product is refused, and the order stays as it was."""
    o = order(shop)
    page = shop.post(f"/orders/{o.id}/edit", data=dict(act="items", product=[shop.pid, ""], qty=["3", "4"]), follow_redirects=True).text
    assert "Choose a product for every line" in page and last(Order, shop).total == 1000
    shop.post(f"/orders/{o.id}/edit", data=dict(act="items", product=[shop.pid, ""], qty=["3", ""]))
    assert last(Order, shop).total == 1500


@needs("f10_today")
def test_changing_products_keeps_the_total_above_the_advance(shop):
    """New order refuses an advance above the total, so Change products does too."""
    o = order(shop, advance="900")                                  # 2 x 500 = 1000
    page = shop.post(f"/orders/{o.id}/edit", data=dict(act="items", product=shop.pid, qty="1"), follow_redirects=True).text
    assert "The promised advance is more than the new total" in page and last(Order, shop).total == 1000


@needs("f04_fulfilment", "f10_today")
def test_delivery_and_discount_are_part_of_the_total(shop):
    o = order(shop, qty=2, delivery="80", discount="100")             # 2 x 500 = 1000
    assert (o.goods, o.total, o.due) == (1000, 980, 980)
    page = shop.post(f"/orders/{o.id}/edit", data=dict(act="items", product=shop.pid, qty=2, delivery="80", discount="1100"), follow_redirects=True).text
    assert "The discount cannot be more than the products cost." in page
    assert last(Order, shop).total == 980                             # the refused change left nothing behind
    pay(shop, "DELIV00001", 980)
    o = deliver(shop, o, cod="0")
    page = shop.get("/profit").text
    assert o.due == 0 and "980" in page and "By product" in page


def test_each_order_keeps_its_own_address(shop):
    first = order(shop, address="Mirpur 6, Dhaka")
    second = order(shop, address="Banani, Dhaka")
    assert first.customer_id == second.customer_id
    assert (db.session.get(Order, first.id).address, second.address) == ("Mirpur 6, Dhaka", "Banani, Dhaka")


def test_chats_with_sizes_and_everything_in_one_line():
    from types import SimpleNamespace as P
    from common.extract import parse_chat
    items = [P(id=n, sku=f"P{n}", name=name, variant=size, label=f"{name} {size}".strip()) for n, (name, size) in enumerate(
        [("Red Kurti", "M"), ("Red Kurti", "L"), ("White Panjabi", "42"), ("Jamdani Saree", "")])]

    def read(text):
        return [(i["name"], i["qty"]) for i in parse_chat(text, items)["items"]]
    assert read("Red kurti size L 2 pcs") == [("Red Kurti L", 2)]
    assert read("white panjabi 42 size 1 pcs") == [("White Panjabi 42", 1)]       # 42 is a size, not a quantity
    assert read("300 tk advance dicchi\n2 x Red Kurti M") == [("Red Kurti M", 2)]
    assert read("লাল কুর্তি L ২টা") == [("Red Kurti L", 2)]
    assert read("red kurti 1 ta") == [("Red Kurti (size not clear)", 1)]          # the owner chooses the size
    got = parse_chat("Red Kurti L ache? 3 ta nibo, sathe jamdani saree 1 ta. Amar number 01700001001, basha Mirpur 6 Dhaka", items)
    assert [(i["name"], i["qty"]) for i in got["items"]] == [("Red Kurti L", 3), ("Jamdani Saree", 1)]
    assert (got["phone"], got["address"]) == ("01700001001", "Mirpur 6 Dhaka")
    assert parse_chat("Red Kurti M 1 ta\nMirpur 10, Road 5, basha 12", items)["address"] == "Mirpur 10, Road 5, basha 12"


@pytest.mark.parametrize("text, want", [
    ("2 x Red Kurti XL\n1 x Red Kurti M", [("Red Kurti XL (size not clear)", 2), ("Red Kurti M", 1)]),      # XL is not sold, and must not vanish
    ("Red kurti 2 ta lagbe\nRed kurti M", [("Red Kurti M", 2)]),
    ("Pen Box ache? 2 ta nibo\nLeather belt ache? 3 ta nibo", [("Pen Box 12 pcs", 2), ("Leather belt", 3)]),
    ("Red Kurti M ache? Amar 2 ta lagbe", [("Red Kurti M", 2)]),
    ("লাল কুর্তি M দুইটা", [("Red Kurti M", 2)]),
    ("red kurti M 2 ta, L 1 ta lagbe", [("Red Kurti M", 2), ("Red Kurti L", 1)]),
    ("1) Red Kurti M\n2) Winter Shawl", [("Red Kurti M", 1), ("Winter Shawl", 1)]),                         # list numbers
    ("12 x Pen Box", [("Pen Box 12 pcs", 12)]),                                                             # 12 is also the pack size
    ("I'm looking for a red kurti", [("Red Kurti (size not clear)", 1)]),                                   # not size M
    ("Face Wash 150 ml 2 ta", [("Face Wash 150ml", 2)]),                                                    # not 50ml
    ("Pen Box 1 ta\nঠিকানা: কাজলা, বরিশাল", [("Pen Box 12 pcs", 1)]),                                        # places, not kajal and shawl
    ("2 x Shampoo & Conditioner", [("Shampoo & Conditioner", 2)]),
    ("২টা ঘড়ি", [("ঘ\u09dcি", 2)])])                                                                        # the same letter typed in two ways
def test_hard_chats(text, want):
    from types import SimpleNamespace as P
    from common.extract import parse_chat
    names = [("Red Kurti", "M"), ("Red Kurti", "L"), ("Pen Box", "12 pcs"), ("Face Wash", "50ml"), ("Face Wash", "150ml"),
             ("Kajal", "Black"), ("Winter Shawl", ""), ("Shampoo & Conditioner", ""), ("ঘ\u09dcি", "")]
    items = [P(id=n, sku=f"Q{n}Z", name=name, variant=size, label=f"{name} {size}".strip()) for n, (name, size) in enumerate(names)]
    assert [(i["name"], i["qty"]) for i in parse_chat(text, items)["items"]] == want


@pytest.mark.parametrize("text, advance", [("Total: 1780 tk\nAdvance: 500 tk", 500), ("890 tk advance 300 tk", 300),
                                           ("300 tk advance dicchi, 2 ta pen", 300), ("advance dite hobe? 2 ta nibo", 0), ("মোট ৮৯০ টাকা\nঅগ্রিম ৩০০ টাকা", 300)])
def test_advance_is_not_the_total(text, advance):
    from common.extract import parse_chat
    assert parse_chat(text)["advance"] == advance
