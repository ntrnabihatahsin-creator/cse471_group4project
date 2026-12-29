"""Tests of the shared part, and of whole-shop work that crosses several features."""
import io
import json
import os
from datetime import timedelta

import pytest

from app import app, db
from common import apis
from common.core import now, today
from common.models import Customer, Expense, Order, OrderItem, Payment, Product, Purchase, SentMail, StockMove, Supplier, User
from common.testing import deliver, last, needs, order, pay, Reply, small_image, status


@needs("f02_payments", "f04_fulfilment", "f09_cash")
def test_whole_order_from_advance_to_settlement(shop):
    o = order(shop, advance="300")                                  # 2 x 500 = 1000, advance 300
    assert "automatically" in pay(shop, "ADV1234567", 300)
    o = last(Order, shop)
    assert (o.total, o.received, o.due) == (1000, 300, 700)
    status(shop, o, "confirmed")
    assert last(Product, shop).available == 8 and last(Product, shop).stock == 10
    status(shop, o, "packed")
    status(shop, o, "dispatched", courier="Pathao", cod="700")
    assert last(Product, shop).stock == 8
    o = status(shop, o, "delivered")
    assert (o.received, o.held, o.due) == (300, 700, 0)             # the courier has it, the owner does not
    shop.post(f"/orders/{o.id}/settle", data=dict(fee="80"))
    o = last(Order, shop)
    assert (o.received, o.held) == (1000, 0)
    assert "৳920.00" in shop.get("/cash").text                       # 300 + 700 - 80


@needs("f01_orders", "f06_suppliers", "f12_reports")
def test_wrong_values_never_save_or_crash(shop):
    for page, data in [
        ("/inventory", dict(sku="B", name="B", cost="-5", price="10")), ("/inventory", dict(sku="B", name="B", cost="nan", price="1")),
        ("/inventory", dict(sku="B", name="B", cost="abc", price="1")), ("/inventory", dict(sku="a1", name="Same SKU", cost="1", price="2")),
        ("/expenses", dict(kind="paid", category="Rent", amount="-10")), ("/expenses", dict(kind="paid", category="Rent", amount="5", on="bad")),
        ("/expenses", dict(kind="paid", category="x" * 300, amount="5")),
        ("/suppliers", dict(name=""))]:
        assert shop.post(page, data=data).status_code == 302, page
    for qty in ("1.5", "--5", "²", "9" * 5000):                      # odd numbers give a message, not a crash
        assert "must be a whole number" in shop.post("/orders/new", data=dict(act="save", phone="01711111111", product=shop.pid, qty=qty)).text
    assert "Enter a mobile number" in shop.post("/orders/new", data=dict(act="save", phone="123", product=shop.pid, qty=1)).text
    assert "Choose a supplier." in shop.post("/purchases/save", data=dict()).text      # this form stays open, with the error
    assert Product.query.filter_by(user_id=shop.uid).count() == 1
    assert not last(Expense, shop) and not last(Order, shop) and not last(Purchase, shop)
    for page in ("/profit?pid=%d&discount=abc" % shop.pid, "/reports?month=bad", "/reports?month=0000", "/reports?month=9999", "/reports?month=9999-12", "/profit?month=9999-12", "/orders?page=99"):
        assert shop.get(page).status_code in (200, 302), page
    shop.post(f"/inventory/{shop.pid}", data=dict(act="count", counted=""))
    assert last(Product, shop).stock == 10                          # an empty count changes nothing


@needs("f04_fulfilment", "f05_matching")
def test_shops_cannot_see_each_other(shop):
    o = order(shop)
    pay(shop, "PRIV123456", 100)
    p = last(Payment, shop)
    other = app.test_client()
    other.post("/register", data=dict(shop="Other", email=f"other{shop.uid}@test.example", password="password1"))
    for page in (f"/orders/{o.id}", f"/customers/{o.customer_id}", f"/inventory/{shop.pid}", f"/reconcile/payment/{p.id}"):
        assert other.get(page).status_code == 404
    assert other.post(f"/orders/{o.id}/status", data=dict(status="confirmed")).status_code == 404
    assert app.test_client().get("/orders").status_code == 302       # not signed in


def test_forms_need_the_hidden_token(shop):
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        shop.post("/suppliers", data=dict(name="Attacker"))
        assert not last(Supplier, shop)
    finally:
        app.config["WTF_CSRF_ENABLED"] = False


@needs("f10_today")
def test_password_guessing_is_stopped(shop):
    email = db.session.get(User, shop.uid).email
    guest = app.test_client()
    for _ in range(8):
        guest.post("/login", data=dict(email=email, password="wrong"))
    reply = guest.post("/login", data=dict(email=email, password="password1"), follow_redirects=True)
    assert "Too many wrong passwords" in reply.text and guest.get("/dashboard").location == "/login"    # the right password, still outside


@needs("f02_payments", "f04_fulfilment")
def test_backup_and_restore(shop):
    o = order(shop, advance="300")
    pay(shop, "BKP1234567", 300)
    deliver(shop, o)
    data = shop.get("/backup").data
    new = app.test_client()
    new.post("/register", data=dict(shop="Copy", email=f"copy{shop.uid}@test.example", password="password1"))
    new.post("/settings/restore", data=dict(file=(io.BytesIO(data), "b.json")))
    new.uid = User.query.order_by(User.id.desc()).first().id
    copy = last(Order, new)
    assert (copy.total, copy.received, copy.held, copy.customer.name) == (1000, 300, 700, "Ayesha")
    new.post("/settings/restore", data=dict(file=(io.BytesIO(data), "b.json")))
    assert Order.query.filter_by(user_id=new.uid).count() == 1        # never twice
    new.post("/settings/restore", data=dict(file=(io.BytesIO(b"junk"), "b.json")))


@needs("f02_payments", "tasks")
def test_daily_task_sends_each_email_once(shop, monkeypatch):
    sent = []
    monkeypatch.setenv("BREVO_API_KEY", "x"), monkeypatch.setenv("BREVO_SENDER", "shop@test.example")
    monkeypatch.setattr(apis.requests, "request", lambda m, url, **k: sent.append(k["json"]) or Reply({"messageId": "1"}, 201))
    pay(shop, "ALR1234567", 50, sender="")
    user = db.session.get(User, shop.uid)
    user.created = user.created - timedelta(days=70)
    db.session.commit()
    robot = app.test_client()
    assert robot.post("/tasks/daily").status_code == 403
    for _ in range(2):
        assert robot.post("/tasks/daily", headers={"X-Task-Key": "task"}).status_code == 200
    mine = [m for m in sent if m["to"][0]["email"] == user.notify_email]
    assert len(mine) == 2 and any("ALR1234567" in m["htmlContent"] for m in mine)
    assert SentMail.query.filter_by(user_id=shop.uid, ok=True).count() == 2


@needs("api")
def test_own_json_api(shop):
    key = {"X-API-Key": db.session.get(User, shop.uid).api_key}
    assert shop.get("/api/orders").status_code == 401
    made = shop.post("/api/orders", headers=key, json=dict(name="Api", phone="01744444444", items=[dict(sku="A1", qty=1)]))
    assert made.status_code == 201 and made.json["total"] == 500
    assert shop.post("/api/orders", headers=key, json=dict(phone="1")).status_code == 400
    assert shop.post("/api/orders", headers=key, data="junk").status_code == 400
    paid = shop.post("/api/payments", headers=key, json=dict(source="merchant", text="You have received Tk 500.00 from 01744444444. TrxID API1234567 at 22/12/2026 10:00"))
    assert paid.json["order"] == made.json["code"] and paid.json["verified"]
    for page in ("products", "orders", "orders/" + made.json["code"], "today", "report"):
        assert shop.get("/api/" + page, headers=key).status_code == 200


@needs("f01_orders", "f06_suppliers", "f10_today")
def test_api_key_is_never_shown_on_a_page(shop):
    made = shop.post("/settings/key", follow_redirects=True).text         # a new key is not shown either
    key = db.session.get(User, shop.uid).api_key
    assert "New API key made" in made and key not in made
    for page in ("/settings", "/dashboard", "/today", "/orders", "/payments", "/customers", "/inventory", "/purchases", "/cash",
                 "/profit", "/expenses", "/reports", "/assistant", "/backup"):
        reply = shop.get(page)
        assert reply.status_code == 200 and key not in reply.text, page


@needs("api")
def test_postman_collection_fits_the_site():
    """Every request goes to a page that exists, on the port from the README, and no key is saved in the file."""
    with open("ReconcileX.postman_collection.json", encoding="utf-8") as file:
        collection = json.load(file)
    values = {row["key"]: row["value"] for row in collection["variable"]}
    assert values["base_url"] == "http://127.0.0.1:5001"
    assert not any(values[name] for name in ("api_key", "brevo_key", "ocrspace_key"))
    site, checked = app.url_map.bind("127.0.0.1"), 0
    for folder in collection["item"]:
        for item in folder["item"]:
            for header in item["request"].get("header", []):              # a key is only a {{placeholder}}
                assert "key" not in header["key"].lower() or header["value"].startswith("{{"), item["name"]
            url = item["request"]["url"]
            url = url if isinstance(url, str) else url["raw"]
            if url.startswith("{{base_url}}"):
                site.match(url.replace("{{base_url}}", "").replace("{{order}}", values["order"]), method=item["request"]["method"])
                checked += 1
    assert checked >= 10


@needs("f04_fulfilment", "f05_matching", "f06_suppliers", "f07_collections")
def test_tabs_join_related_pages(shop):
    """Each page shows every tab of its group, and only its own tab is marked as open."""
    groups = [("orders", "pipeline"), ("payments", "reconcile", "proofs"), ("customers", "collections"), ("purchases", "suppliers")]
    for group in groups:
        for here in group:
            reply = shop.get("/" + here)
            assert reply.status_code == 200, here
            tabs = reply.text.split('<nav class="tabs"')[1].split("</nav>")[0]
            assert all(f'href="/{page}"' in tabs for page in group), here
            assert tabs.count("aria-current") == 1 and f'href="/{here}" class="on"' in tabs, here


@needs("f04_fulfilment", "f06_suppliers", "f07_collections", "f10_today")
def test_menu_keeps_the_right_item_lit(shop):
    """The menu has 12 items, and pages inside a tab or a link light up the item they belong to."""
    o = order(shop)
    pay(shop, "MENU123456", "100")
    shop.post("/suppliers", data=dict(name="Karim Textiles", phone="01711111111"))
    pages = {"/today": "/dashboard", "/dashboard": "/dashboard", "/orders": "/orders", "/pipeline": "/orders", "/orders/new": "/orders",
             f"/orders/{o.id}": "/orders", "/payments": "/payments", "/reconcile": "/payments",
             "/proofs": "/payments", f"/reconcile/payment/{last(Payment, shop).id}": "/payments",
             f"/payments/{last(Payment, shop).id}/edit": "/payments", "/customers": "/customers", "/collections": "/customers",
             f"/customers/{o.customer_id}": "/customers", "/inventory": "/inventory", f"/inventory/{shop.pid}": "/inventory",
             "/purchases": "/purchases", "/suppliers": "/purchases", f"/suppliers/{last(Supplier, shop).id}": "/purchases",
             "/cash": "/cash", "/profit": "/profit", "/expenses": "/expenses", "/reports": "/reports", "/settings": "/settings",
             "/assistant": "/assistant"}
    for page, item in pages.items():
        reply = shop.get(page)
        assert reply.status_code == 200, page
        menu = reply.text.split('id="side"')[1].split("</nav>")[0]
        assert menu.count('<a class="nl') == 12, page
        assert menu.count("aria-current") == 1 and f'<a class="nl on" aria-current="page" href="{item}"' in menu, page


@needs("f01_orders")
def test_page_bar_counts_and_keeps_the_filter(shop):
    """60 orders make 3 pages of 25. The bar counts them, and its links keep the chosen status."""
    buyer = order(shop, qty=1).customer_id
    db.session.add_all([Order(user_id=shop.uid, customer_id=buyer, code=f"BAR-{n}") for n in range(59)])
    db.session.commit()
    bars = {}
    for n in (1, 2, 3):
        bars[n] = shop.get(f"/orders?status=new&page={n}").text.split('<nav class="pager"')[1].split("</nav>")[0]
        assert f'aria-current="page">{n}</span>' in bars[n] and bars[n].count("aria-current") == 1
    assert "Showing 1–25 of 60" in bars[1] and "Showing 26–50 of 60" in bars[2] and "Showing 51–60 of 60" in bars[3]
    assert [bars[n].count("aria-disabled") for n in (1, 2, 3)] == [1, 0, 1]          # no Previous on page 1, no Next on page 3
    assert 'href="/orders?page=3&amp;status=new"' in bars[2] and 'href="/orders?page=1&amp;status=new"' in bars[2]
    past = shop.get("/orders?status=new&page=99").text.split('<nav class="pager"')[1].split("</nav>")[0]
    assert "Nothing on this page" in past and 'href="/orders?page=3&amp;status=new">‹ Previous' in past    # back to the last real page
    assert '<nav class="pager"' not in shop.get("/orders?status=packed").text        # a short list has no bar


def test_sign_in_pages_load_the_script(shop):
    """app.js puts back what was typed, so these pages need it too."""
    for page in ("/login", "/register"):
        assert "app.js" in app.test_client().get(page).text, page


@needs("f01_orders", "f02_payments", "f06_suppliers")
def test_only_unsaved_work_asks_before_leaving(shop):
    """app.js looks for data-unsaved, so it must be there with a draft and missing without one."""
    for page in ("/payments", "/purchases", "/orders/new"):
        assert "data-unsaved" not in shop.get(page).text, page
    message = "You have received Tk 700.00 from 01711111111. TrxID KEEP12345A at 22/12/2026 14:30"
    assert "data-kept data-unsaved" in shop.post("/payments/read", data=dict(source="merchant", text=message)).text
    assert "data-kept data-unsaved" in shop.post("/purchases", data=dict(text="Red Kurti 10 x 350 = 3500\nTotal 3500")).text
    assert "data-kept data-unsaved" in shop.post("/orders/new", data=dict(act="read", chat="Phone: 01712345678\n2 x Red Kurti")).text
    assert "data-unsaved" not in shop.post("/orders/new", data=dict(act="read", chat="")).text      # nothing was read


def test_online_database_setting():
    """Neon needs prepared statements off. This only reads the settings and connects to nothing."""
    import subprocess
    import sys
    code = "from common import core; print(core.app.config['SQLALCHEMY_ENGINE_OPTIONS'])"
    env = dict(os.environ, DATABASE_URL="postgres://user:pw@localhost/none", SECRET_KEY="test")
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(app.static_folder)))
    assert "'prepare_threshold': None" in done.stdout, done.stderr


@needs("demo", "f10_today")
def test_demo_shop_is_consistent_and_resets(shop):
    from common import demo
    with app.test_request_context():
        user = demo.ensure_demo()
        demo.reset_demo(user)
        orders = Order.query.filter_by(user_id=user.id).all()
        assert len(orders) > 80 and all(p.stock >= 0 for p in Product.query.filter_by(user_id=user.id))
        assert min(m.at for m in StockMove.query.filter_by(user_id=user.id)).date() < today() - timedelta(days=150)
        for p in Product.query.filter_by(user_id=user.id):           # the history adds up to the stock
            assert sum(m.qty for m in StockMove.query.filter_by(product_id=p.id)) == p.stock
    other = db.session.get(User, shop.uid)
    with app.test_request_context(), pytest.raises(RuntimeError):
        demo.reset_demo(other)
    client = app.test_client()
    client.post("/demo")
    page = client.get("/today").text
    for kind in ("Amount differs", "ID already used", "Payment overdue", "Not confirmed", "No order", "Delivery delayed",
                 "Refund to pay", "Supplier bill", "Courier settlement", "Bill due", "Low stock"):
        assert kind in page, kind


def test_online_text_with_a_wrong_money_sign():
    """OCR.space shows the taka sign as another sign. The fee is skipped, and an amount without any sign is not guessed."""
    from common.extract import find_amount, fix_taka_sign
    assert find_amount(fix_taka_sign("Successful\t\r\n₺4,859.50\t\r\nCharge\t$5.00")) == 4859.5
    assert find_amount(fix_taka_sign("Successful\t\r\n64,859.50\t\r\nCharge\t$5.00")) == 0


def test_online_receipt_with_tabs():
    from common.extract import parse_receipt
    got = parse_receipt("Mirpur Fabrics\t\r\nReceipt No: MM-1\t\r\nJute Tote Bag\t13\t230\t2,990\t\r\nTotal 2,990\t\r\n")
    assert got["supplier"] == "Mirpur Fabrics" and got["checked"]
    assert [(i["name"], i["qty"], i["cost"]) for i in got["items"]] == [("Jute Tote Bag", 13, 230)]


@needs("f01_orders")
def test_a_new_column_is_added_to_an_older_database(shop):
    from common.core import add_missing_columns
    order(shop)
    for column in ("delivery", "address"):
        db.session.execute(db.text(f'ALTER TABLE "{Order.__table__.name}" DROP COLUMN {column}'))
    db.session.commit()
    add_missing_columns()
    o = last(Order, shop)
    assert (o.delivery, o.address, o.total) == (0, "", 1000)          # the old order is still there and still right
    add_missing_columns()                                             # running it again changes nothing


@needs("f01_orders")
def test_a_backup_from_before_the_new_columns_still_restores(shop):
    order(shop)
    backup = json.loads(shop.get("/backup").data)
    for row in backup["tables"][Order.__table__.name]:
        for column in ("delivery", "discount", "address"):
            row.pop(column)
    new = app.test_client()
    new.post("/register", data=dict(shop="New", email=f"r{shop.uid}@test.example", password="password1"))
    page = new.post("/restore", data=dict(file=(io.BytesIO(json.dumps(backup).encode()), "b.json")), follow_redirects=True).text
    assert "not a valid" not in page
    assert Order.query.order_by(Order.id.desc()).first().total == 1000


@needs("demo", "f02_payments")
@pytest.mark.parametrize("kind", ["clothing", "stationery", "beauty"])
def test_sample_shop_and_its_message_files(kind, monkeypatch):
    """Build the shop, then put its own text files through the same steps as the website."""
    from common import demo
    from common import extract
    from common import sample_shops
    from module1.f02_payments.rules import add_payment
    monkeypatch.setattr(demo, "START", None)
    folder, data = sample_shops.HERE / "samples" / kind, sample_shops.load(kind)
    with app.test_request_context():
        user = sample_shops.fill(kind)
        assert "DEMO" not in user.shop and not user.is_demo
        with pytest.raises(SystemExit):
            sample_shops.fill(kind)                                   # it never runs twice
        products = Product.query.filter_by(user_id=user.id).all()
        for p in products:                                            # the history adds up to the stock
            assert p.available >= 0 and sum(m.qty for m in StockMove.query.filter_by(product_id=p.id)) == p.stock
        sku = {p.id: p.sku for p in products}
        for chat in data["chats"]:
            got, want = extract.parse_chat((folder / "1-ORDERS-new-order" / f"order-{chat['file']}-PASTE.txt").read_text(encoding="utf-8"), products), chat["expect"]
            assert {sku[i["product_id"]]: i["qty"] for i in got["items"] if i["product_id"]} == want["items"], chat["file"]
            assert [i["name"] for i in got["items"] if not i["product_id"]] == want.get("unclear", []), chat["file"]
            assert (got["phone"], got["advance"]) == (want["phone"], want.get("advance", 0)), chat["file"]
        for receipt in data["receipts_to_read"]:
            got = extract.parse_receipt((folder / "4-PURCHASES-read-a-receipt" / f"receipt-{receipt['file']}-PASTE.txt").read_text(encoding="utf-8"), products)
            assert got["checked"] and [[i["qty"], i["cost"]] for i in got["items"]] == [line[1:] for line in receipt["lines"]]
        for file, count in (("1-bkash", 1), ("2-nagad", 1), ("3-rocket", 1), ("4-three-together", 3), ("5-confirms-waiting-payment", 1), ("6-bangla", 1)):
            messages = extract.split_messages((folder / "3-PAYMENTS-my-own-wallet-record" / f"wallet-{file}-PASTE.txt").read_text(encoding="utf-8"))
            paid = [add_payment(extract.parse_payment(text), "merchant")[0] for text in messages]
            assert len(paid) == count and all(p.verified for p in paid) and paid[0].order, file
        db.session.commit()


@needs("demo", "f04_fulfilment", "f06_suppliers", "f07_collections", "f10_today")
def test_sample_shops_are_normal_accounts(shop, monkeypatch):
    from common import demo
    from common import sample_shops
    from common import core
    emails = [sample_shops.load(kind)["email"] for kind in sample_shops.KINDS]

    def free_the_emails():                                            # other tests make these shops too
        for user in User.query.filter(User.email.in_(emails)):
            user.email = f"old{user.id}@test.example"
        db.session.commit()

    def enter(email, password=sample_shops.PASSWORD):
        browser = app.test_client()
        browser.post("/login", data=dict(email=email, password=password))
        return browser if browser.get("/dashboard").status_code == 200 else None
    free_the_emails()
    monkeypatch.setattr(core, "ONLINE", False)
    monkeypatch.setattr(demo, "ONLINE", False)                        # demo.py has its own copy of this setting
    monkeypatch.delenv("ONE_SHOP", raising=False)
    page = app.test_client().get("/login").text
    assert "Shapla" not in page and "sample" not in page and "ractice" not in page
    assert app.test_client().post("/practice/clothing").status_code == 404

    with monkeypatch.context() as online:                             # online nothing is made by signing in
        online.setattr(core, "ONLINE", True)
        assert not enter(emails[0])
    with monkeypatch.context() as own_file:                           # a database file that holds one shop
        own_file.setenv("ONE_SHOP", "1")
        assert not enter(emails[0])
    with monkeypatch.context() as no_samples:                         # the Docker image has no samples folder
        no_samples.setattr(sample_shops, "HERE", sample_shops.HERE / "missing")
        assert not enter(emails[0])
    assert not enter(emails[0], "wrong-password") and not enter("nobody@test.example")
    assert not User.query.filter(User.email.in_(emails)).first()

    client = enter(emails[0])                                         # made now
    user = User.query.filter_by(email=emails[0]).one()
    assert not user.is_demo and not user.cloud_ocr
    for address in ("/dashboard", "/today", "/orders", "/pipeline", "/payments", "/reconcile", "/proofs", "/customers", "/collections", "/inventory",
                    "/purchases", "/suppliers", "/cash", "/profit", "/expenses", "/reports", "/settings", "/orders/new"):
        page = client.get(address)
        assert page.status_code == 200, address
        assert not [word for word in ("demo", "sample shop", "practice", "made up") if word in page.text.lower()], address

    def picture():
        db.session.expire_all()
        return ([(o.code, o.status, o.total, o.due, o.tracking) for o in Order.query.filter_by(user_id=user.id).order_by(Order.id)],
                [(p.sku, p.stock) for p in Product.query.filter_by(user_id=user.id).order_by(Product.id)])
    fresh = picture()
    assert len(fresh[0]) == 96 and "Shapla Threads" in client.get("/dashboard").text and "Red Kurti" in client.get("/inventory").text
    assert [row[4] for row in fresh[0] if row[0] == "ORD1083"] == ["TRK21083"]      # the same on every laptop
    client.post("/inventory", data=dict(sku="NEW", name="Extra", cost="1", price="2", stock="1", low="0"))
    client.post("/settings", data=dict(shop="Renamed", vat_day="3", google_form_id="FORM"))
    client.post("/settings/password", data=dict(old=sample_shops.PASSWORD, new="another-password"))
    assert not enter(emails[0]) and "Extra" in enter(emails[0], "another-password").get("/inventory").text      # nothing is made twice
    assert "Extra" not in shop.get("/inventory").text

    run = app.test_cli_runner().invoke
    changed = picture()
    assert run(args=["demo", "shoes"]).exit_code and run(args=["demo", "clothing"], input="n\n").exit_code and picture() == changed
    assert run(args=["demo", "clothing"], input="y\n").exit_code == 0       # exactly the first day again
    assert picture() == fresh and user.shop == "Shapla Threads" and (user.vat_day, user.google_form_id) == (15, "") and enter(emails[0])

    def stopped(self):
        raise RuntimeError("the computer was switched off")
    with monkeypatch.context() as broken, app.test_request_context():
        broken.setattr(sample_shops.Shop, "last_days", stopped)
        with pytest.raises(RuntimeError):
            demo.reset_demo(db.session.get(User, user.id))
        db.session.rollback()
    assert picture() == fresh and not sample_shops.MAKING.locked()    # a reset that stops halfway keeps the old records
    free_the_emails()


@needs("f06_suppliers", "f07_collections", "f10_today")
def test_phone_button_is_only_where_numbers_are_hidden(shop):
    button, full, hidden = "phone numbers</button>", "01711111111", "017****111"
    empty = ["/orders", "/customers", "/collections", "/payments", "/suppliers"]
    assert not [page for page in empty if button in shop.get(page).text]          # nothing to show yet
    o = order(shop)
    pay(shop, "PHONE12345", 100)
    shop.post("/suppliers", data=dict(name="Rahim Textiles", phone=full))
    p, s = last(Payment, shop), last(Supplier, shop)
    pages = empty + [f"/orders/{o.id}", f"/customers/{o.customer_id}", f"/reconcile/payment/{p.id}", f"/suppliers/{s.id}"]
    for page in pages:
        text = shop.get(page).text
        assert text.count("Show " + button) == 1 and hidden in text, page
    for page in ("/dashboard", "/today", "/inventory", "/cash", "/reports", "/settings", "/orders/new"):
        assert button not in shop.get(page).text, page
    message = "You have received Tk 700.00 from 01711111111. TrxID KEEP12345A at 22/12/2026 14:30"
    assert button not in shop.post("/payments/read", data=dict(source="merchant", text=message)).text      # first save or discard

    back = shop.post("/reveal", headers={"Referer": "http://localhost/customers?search=Ayesha"})
    assert back.location.endswith("/customers?search=Ayesha")                     # the same page, with the search kept
    for page in pages:
        text = shop.get(page).text
        assert text.count("Hide " + button) == 1 and full in text and hidden not in text, page
    shop.post("/reveal")
    assert hidden in shop.get("/customers").text and full not in shop.get("/customers").text


@needs("demo", "f10_today")
def test_signing_in_opens_home(shop):
    from common import demo
    email = db.session.get(User, shop.uid).email
    client = app.test_client()
    assert client.get("/").location == "/login"
    assert client.post("/login", data=dict(email=email, password="password1")).location == "/dashboard"
    assert client.get("/").location == "/dashboard"
    with app.test_request_context():
        demo.ensure_demo()
    assert app.test_client().post("/demo").location == "/dashboard"
    assert '<h1 class="mb-1">Home</h1>' in client.get("/dashboard").text and "Back to Home" in client.get("/today").text


@needs("f07_collections", "f10_today")
def test_months_have_names_and_one_is_not_many(shop):
    from common.core import many, month_name
    assert [month_name(t) for t in ("2026-12", "2026")] == ["December 2026", "2026"]
    assert [many(n, "day") for n in (0, 1, 2)] == ["0 days", "1 day", "2 days"]
    order(shop)
    report, records = shop.get("/reports?month=2026-12").text, shop.get("/reports/records?month=2026-12&figure=cash").text
    assert "Report for December 2026" in report and "Compared with November 2026" in report
    assert "Cash received, December 2026" in records and 'href="/reports?month=2026-12"' in records    # the link keeps the short form
    assert "Report for 2026<" in shop.get("/reports?month=2026").text
    shop.post("/expenses", data=dict(kind="due", category="Rent", amount="100", note="Shop", on=(today() - timedelta(days=1)).isoformat()))
    assert "1 day late" in shop.get("/today").text
    last(Order, shop).promised = today() - timedelta(days=1)
    db.session.commit()
    assert " · 1 day late" in shop.get("/collections").text
    assert "The 1" not in shop.get("/reports/records").text and "1 record behind" in shop.get("/reports/records").text
    order(shop, discount="500")                                                     # sold for 500, cost 600
    assert "1 order made an estimated loss" in shop.get("/reports").text


@needs("f02_payments")
def test_online_reading_works_without_tesseract(shop, monkeypatch):
    from common import extract

    def missing(*_):
        raise type("TesseractNotFoundError", (Exception,), {})()
    monkeypatch.setattr(extract, "tesseract", missing)
    monkeypatch.setattr(extract, "repair_payment", missing)
    shop.post("/settings", data=dict(shop="Test", cloud_ocr="on"))
    monkeypatch.setattr(apis, "cloud_ocr", lambda data: "bKash Amount 500.00 Transaction ID ABC1234567")
    page = shop.post("/payments/read", data=dict(source="buyer", images=(io.BytesIO(small_image()), "a.png"))).text
    assert "ABC1234567" in page and "Check before saving" in page


def test_the_real_reason_is_shown_when_an_image_is_not_read(monkeypatch):
    from common import extract

    def missing(*_):
        raise type("TesseractNotFoundError", (Exception,), {})()

    def limit(data):
        raise apis.ApiError("OCR.space free limit reached. Try again later.")
    monkeypatch.setattr(apis, "cloud_ocr", limit)
    for local in (missing, lambda *_: ""):                          # without Tesseract, and with one that finds nothing
        monkeypatch.setattr(extract, "tesseract", local)
        text, why = extract.read_image(small_image(), extract.score_payment, True)
        assert text == "" and "free limit reached" in why
        text, why = extract.read_image(small_image(), extract.score_payment, False)
        assert text == "" and "Online reading is off" in why


def guide(shop):
    """{title: row} of the advice on Home."""
    from flask import g
    from common.core import month_bounds
    from common.core import previous_month
    from module3.f08_profit.rules import profit_figures
    from module3.f09_cash.rules import cash_figures
    from module3.f10_today.rules import money_guide
    db.session.expire_all()
    g.user = db.session.get(User, shop.uid)
    start, end = month_bounds()
    rows = money_guide(Order.query.filter_by(user_id=shop.uid).all(), cash_figures(), profit_figures(start, end),
                       profit_figures(*month_bounds(previous_month(start))))
    return {row["title"]: row for row in rows}


@needs("f10_today")
def test_password_reset_by_email(shop, monkeypatch):
    import re
    from common import auth
    user = db.session.get(User, shop.uid)
    sent, visitor = [], app.test_client()
    ask = lambda email, **more: visitor.post("/forgot", data=dict(email=email), follow_redirects=True, **more).text
    assert "Email is not set up" in ask(user.email)
    monkeypatch.setenv("BREVO_API_KEY", "test")
    monkeypatch.setenv("BREVO_SENDER", "test@test.example")
    monkeypatch.setattr(auth, "send_email", lambda to, subject, html: sent.append((to, html)))
    known, unknown = ask(user.email, headers={"Host": "evil.example"}), ask("nobody@test.example")
    assert "a link is on its way" in known and "a link is on its way" in unknown                # the answer gives nothing away
    assert len(sent) == 1 and sent[0][0] == user.email and "evil.example" not in sent[0][1]
    link = re.search(r"href='http://127.0.0.1:5001(/reset/[^']+)'", sent[0][1]).group(1)
    assert "no longer valid" in visitor.get(link[:-3] + "abc", follow_redirects=True).text
    assert "at least 8" in visitor.post(link, data=dict(password="short"), follow_redirects=True, headers={"Referer": "http://localhost" + link}).text
    assert "Password changed" in visitor.post(link, data=dict(password="password2"), follow_redirects=True).text
    assert "no longer valid" in visitor.get(link, follow_redirects=True).text                    # it works once
    assert shop.get("/dashboard").location == "/login"                                           # old sign-ins stop
    assert visitor.post("/login", data=dict(email=user.email, password="password2")).location == "/dashboard"
    for _ in range(5):
        ask(user.email)
    assert len(sent) == 3                                                                        # at most 3 emails an hour


def test_old_reset_link_is_refused(shop, monkeypatch):
    import time
    from common.core import pw_stamp
    from common.auth import reset_links
    link = "/reset/" + reset_links().dumps([shop.uid, pw_stamp(db.session.get(User, shop.uid))])
    assert shop.get(link).status_code == 200
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 1900)
    assert "no longer valid" in app.test_client().get(link, follow_redirects=True).text


@needs("f01_orders")
def test_signed_out_after_two_hours_without_use(shop):
    with shop.session_transaction() as cookie:
        cookie["seen"] -= 3600
    assert shop.get("/orders").status_code == 200                     # one hour is fine, and it counts as use
    with shop.session_transaction() as cookie:
        cookie["seen"] -= 7201
    assert "Please sign in again" in shop.get("/orders", follow_redirects=True).text


@needs("f01_orders")
def test_changing_the_password_keeps_this_browser_only(shop):
    user, other = db.session.get(User, shop.uid), app.test_client()
    other.post("/login", data=dict(email=user.email, password="password1"))
    shop.post("/settings/password", data=dict(old="password1", new="password3"))
    assert shop.get("/orders").status_code == 200 and other.get("/orders").location == "/login"


@needs("f10_today")
def test_browser_rules_are_sent_with_every_page(shop):
    rules = shop.get("/dashboard").headers
    assert "script-src 'self';" in rules["Content-Security-Policy"] and "https://wa.me" in rules["Content-Security-Policy"]
    assert rules["X-Content-Type-Options"] == "nosniff" and "Strict-Transport-Security" not in rules      # only online


@needs("f10_today")
def test_home_and_reports_stay_quick_in_a_busy_shop(shop):
    """Counts questions to the database, not seconds: the number is the same on every computer."""
    from sqlalchemy import event
    customer = Customer(user_id=shop.uid, name="Busy", phone="01712345678")
    for n in range(1200):
        o = Order(user_id=shop.uid, customer=customer, code=f"B{n}", status="delivered", created=now() - timedelta(days=n % 300))
        o.items.append(OrderItem(product_id=shop.pid, name="Red Kurti", qty=1, price=500, cost=300))
        o.payments.append(Payment(user_id=shop.uid, txn_id=f"BUSY{n}", txn_key=f"BUSY{n}", amount=500, paid_at=o.created))
        db.session.add(o)
    db.session.commit()
    asked = []
    note = lambda *details: asked.append(details[2])
    event.listen(db.engine, "before_cursor_execute", note)
    try:
        for page in ("/dashboard", "/reports", "/reconcile", "/cash", "/today"):
            asked.clear()
            assert shop.get(page).status_code == 200
            assert len(asked) <= 60, f"{page} asked the database {len(asked)} times"
    finally:
        event.remove(db.engine, "before_cursor_execute", note)


@needs("f02_payments", "f07_collections", "f09_cash")
def test_a_page_after_saving_shows_the_new_record(shop):
    order(shop)
    assert "৳1,000.00" in shop.get("/collections").text
    pay(shop, "FRESHCASH1", 1000)
    assert guide(shop)["Safe to spend"]["answer"] == "৳1,000.00" and "৳1,000.00" in shop.get("/cash").text


@needs("f01_orders", "f02_payments", "f03_inventory")
def test_search_finds_only_this_shops_records(shop):
    order(shop)
    pay(shop, "FINDMEPAY1", 1000)
    other = app.test_client()
    other.post("/register", data=dict(shop="Other", email=f"search{shop.uid}@test.example", password="password1"))
    name = last(Order, shop).customer.name
    for page, word, found in (("/customers", name[:4].lower(), name), ("/inventory", "kurti", "Red Kurti"), ("/payments", "findme", "FINDMEPAY1")):
        assert found in shop.get(f"{page}?search={word}").text and found not in other.get(f"{page}?search={word}").text
        nothing = shop.get(f"{page}?search=%25").text                 # % is an ordinary letter, not "everything"
        assert "matches that search" in nothing


@needs("f06_suppliers", "f07_collections", "f10_today")
def test_every_box_has_a_name_for_screen_readers(shop):
    from html.parser import HTMLParser
    o = order(shop)

    class Boxes(HTMLParser):
        def __init__(self):
            super().__init__()
            self.labels, self.boxes, self.inside, self.titles = set(), [], 0, 0

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            self.titles += tag == "h1"
            if tag == "label":
                self.inside += 1
                self.labels.add(a.get("for"))
            if tag == "img":
                assert "alt" in a
            if tag in ("input", "select", "textarea") and a.get("type") != "hidden" and "hidden" not in a:
                self.boxes.append((a.get("id"), a.get("name"), "aria-label" in a or self.inside > 0))

        def handle_endtag(self, tag):
            self.inside -= tag == "label"

    pages = ["/dashboard", "/orders", "/orders/new", f"/orders/{o.id}", "/payments", "/customers", "/collections", "/inventory", f"/inventory/{shop.pid}",
             "/purchases", "/suppliers", "/cash", "/profit", "/expenses", "/reports", "/settings", "/login", "/register", "/forgot"]
    for page in pages:
        found = Boxes()
        found.feed((app.test_client() if page in ("/login", "/register", "/forgot") else shop).get(page).text)
        assert found.titles == 1, f"{page} has {found.titles} main titles"
        nameless = [name for id_, name, named in found.boxes if not named and id_ not in found.labels]
        assert not nameless, f"{page}: {nameless}"


def test_text_is_dark_enough_to_read():
    """WCAG level AA asks for a contrast of 4.5 to 1. The pairs are read from the real style file."""
    import re
    css = open("common/static/style.css", encoding="utf-8").read()
    colour = dict(re.findall(r"--(\w[\w-]*):(#[0-9a-f]{6})", css))

    def light(code):
        parts = [int(code[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g_, b = [p / 12.92 if p <= .03928 else ((p + .055) / 1.055) ** 2.4 for p in parts]
        return .2126 * r + .7152 * g_ + .0722 * b

    pairs = [(colour["ink"], colour["bg"]), (colour["mut"], colour["bg"]), (colour["mut"], "#ffffff"), ("#ffffff", colour["brand"]),
             (colour["brand-d"], colour["bg"]), ("#ffffff", colour["hero"]), ("#d9ece8", colour["side"])]
    pairs += [(text, back) for back, text in re.findall(r"\.tag[.\w]*\{background:(#[0-9a-f]{6});color:(#[0-9a-f]{6})", css)]
    for text, back in pairs:
        high, low = sorted((light(text), light(back)), reverse=True)
        assert (high + .05) / (low + .05) >= 4.5, (text, back)


@needs("demo", "f07_collections", "f10_today")
def test_one_command_makes_six_separate_shops(monkeypatch):
    from common import demo
    from common import sample_shops
    run = app.test_cli_runner().invoke
    monkeypatch.setattr(demo, "START", None)
    monkeypatch.setenv("SHOPS_PASSWORD", sample_shops.PASSWORD)       # the public one is refused
    assert "First set SHOPS_PASSWORD" in run(args=["shops"]).output
    password = "only-for-this-test"
    monkeypatch.setenv("SHOPS_PASSWORD", password)
    emails = [sample_shops.load(kind)["email"] for kind in sample_shops.KINDS]
    with app.app_context():
        for user in User.query.filter(User.email.in_(emails)):        # other tests made some of these
            user.email = f"old{user.id}@test.example"
        db.session.commit()
    from sqlalchemy import event
    asked = []
    note = lambda *details: asked.append(1)
    with app.app_context():
        engine = db.engine
    event.listen(engine, "before_cursor_execute", note)
    first = run(args=["shops"])
    event.remove(engine, "before_cursor_execute", note)
    if engine.dialect.name == "postgresql":
        assert len(asked) < 400                                       # copied in batches, so it is quick over the internet
    assert first.exit_code == 0 and first.output.count(": ready") + first.output.count("already there") == 6 and password not in first.output
    with app.app_context():
        before = Order.query.count()
    assert run(args=["shops"]).output.count("already there") == 6
    with app.app_context():
        check_six_shops(emails, password, before)


def check_six_shops(emails, password, before):
    assert Order.query.count() == before                              # the second run adds nothing
    owners = User.query.filter(User.email.in_(emails)).all()
    assert len(owners) == 5
    orders = {u.id: Order.query.filter_by(user_id=u.id).all() for u in owners}
    for owner in owners:
        assert len(orders[owner.id]) >= 80 and max(o.created for o in orders[owner.id]).date() == today()
        for p in Product.query.filter_by(user_id=owner.id):           # the history adds up to the stock
            assert p.available >= 0 and sum(m.qty for m in StockMove.query.filter_by(product_id=p.id)) == p.stock
        client = app.test_client()
        assert client.post("/login", data=dict(email=owner.email, password=password)).location == "/dashboard"
        for page in ("/dashboard", "/orders", "/reports", "/profit", "/cash", "/collections", "/reconcile"):
            assert client.get(page).status_code == 200
        for other in owners:                                          # nobody can open another shop's order
            seen = client.get(f"/orders/{orders[other.id][0].id}").status_code
            assert seen == (200 if other is owner else 404)


@needs("demo", "f07_collections")
def test_settings_is_short_and_collections_has_its_name(shop):
    page = shop.get("/settings").text
    for card in ("Connections", "API key", "Reset the demo shop"):
        assert card not in page
    assert "Save settings" in page and "Change password" in page
    assert "Download backup" in page and "Restore into an empty shop" in page
    assert ">Collections</a>" in shop.get("/customers").text and "<title>Collections" in shop.get("/collections").text


@pytest.fixture
def boss(shop, monkeypatch):
    """The signed-in admin."""
    from common.auth import ADMIN_ID, ensure_admin
    monkeypatch.setenv("ADMIN_PASSWORD", "only-for-this-test")
    ensure_admin()
    client = app.test_client()
    assert client.post("/login", data=dict(email=ADMIN_ID, password="only-for-this-test")).location == "/admin"
    return client


@needs("api", "f01_orders", "f10_today")
def test_admin_sees_counts_and_can_pause_a_shop(shop, boss):
    o = order(shop)
    user = db.session.get(User, shop.uid)
    page = boss.get("/admin").text
    assert user.email in page and o.code not in page and o.customer.name not in page
    assert boss.get("/dashboard").location == "/admin" and boss.get(f"/orders/{o.id}").location == "/admin"
    key, email = user.api_key, user.email
    boss.post(f"/admin/shops/{shop.uid}/pause")
    assert "paused by the admin" in shop.get("/orders", follow_redirects=True).text                 # signed out at once
    again = app.test_client().post("/login", data=dict(email=email, password="password1"), follow_redirects=True).text
    assert "paused by the admin" in again and "Available cash" not in again
    assert app.test_client().get("/api/orders", headers={"X-API-Key": key}).status_code == 403
    boss.post(f"/admin/shops/{shop.uid}/reactivate")
    back = app.test_client()
    back.post("/login", data=dict(email=email, password="password1"))
    assert o.code in back.get("/orders").text                                                       # nothing was lost
    db.session.expire_all()
    assert db.session.get(User, shop.uid).last_seen == today()
    assert boss.post(f"/admin/shops/{shop.uid}/delete").status_code == 404


def test_only_the_admin_opens_the_admin_page(shop, boss, monkeypatch):
    from common.auth import ADMIN_ID, ensure_admin
    for client in (shop, app.test_client()):
        assert client.get("/admin").location == "/login"
        assert client.post(f"/admin/shops/{shop.uid}/pause").location == "/login"
    db.session.expire_all()
    assert not db.session.get(User, shop.uid).paused
    app.test_client().post("/register", data=dict(shop="Fake", email=ADMIN_ID, password="password1"))
    assert User.query.filter_by(email=ADMIN_ID).one().role == "admin"
    boss_id = User.query.filter_by(email=ADMIN_ID).one().id
    assert boss.post(f"/admin/shops/{boss_id}/pause").status_code == 404
    monkeypatch.setenv("ADMIN_PASSWORD", "another-long-one")                                        # .env always wins
    ensure_admin()
    assert boss.get("/admin").location == "/login"
    assert app.test_client().post("/login", data=dict(email=ADMIN_ID, password="another-long-one")).location == "/admin"


def test_email_links_use_the_address_of_the_website(monkeypatch):
    from common.auth import site_address
    for name in ("SITE_URL", "VERCEL_PROJECT_PRODUCTION_URL", "RENDER_EXTERNAL_URL"):
        monkeypatch.delenv(name, raising=False)
    assert site_address() == "http://127.0.0.1:5001"
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "shop.vercel.app")
    assert site_address() == "https://shop.vercel.app"
    monkeypatch.setenv("SITE_URL", "https://my-shop.example/")
    assert site_address() == "https://my-shop.example"


def test_an_upload_that_is_too_large_gets_a_clear_message(shop):
    big = (io.BytesIO(b"x" * (4 * 1024 * 1024 + 1)), "big.jpg")
    reply = shop.post("/payments/read", data=dict(images=big), content_type="multipart/form-data")
    assert reply.status_code == 413 and "up to 4 MB" in reply.text
