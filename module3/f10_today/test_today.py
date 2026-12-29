"""Tests of F10. Run them with:  python -m pytest module3/f10_today"""
from datetime import timedelta

from app import db
from common import apis
from common.core import now, today
from common.models import Audit, Order, Payment, Product, StockMove, User
from common.testing import deliver, needs, order, pay, Reply, spend, status


pytestmark = needs("f10_today")


def test_api_failure_is_a_message_not_a_crash(shop, monkeypatch):
    monkeypatch.setenv("BREVO_API_KEY", "x"), monkeypatch.setenv("BREVO_SENDER", "shop@test.example")

    def broken(*a, **k):
        raise apis.requests.ConnectionError()
    monkeypatch.setattr(apis.requests, "request", broken)
    assert "could not be reached" in shop.post("/today/email/alerts", follow_redirects=True).text
    monkeypatch.setattr(apis.requests, "request", lambda *a, **k: Reply(code=401))
    assert "refused access" in shop.post("/today/email/monthly", follow_redirects=True).text


@needs("f04_fulfilment")
def test_dashboard_and_matching_show_the_same_counts(shop):
    """Courier cash is not a customer payment to match, so neither page counts it."""
    import re
    deliver(shop, order(shop))
    paid = order(shop, qty=1, phone="01722222222")
    pay(shop, "SAME123456", "500", sender="01722222222", text=paid.code)
    for txn, amount in (("MAYB123456", "77"), ("MAYB223456", "78")):                # part of the first order, from its customer's phone
        pay(shop, txn, amount, sender="01711111111")
    for txn, amount in (("NONE123456", "99999"), ("NONE223456", "88888")):          # fit no order
        pay(shop, txn, amount, sender="01999999999")
    pay(shop, "NONE323456", "77777", source="buyer", sender="01999999999")          # a customer's screenshot, not in the wallet yet
    assert Payment.query.filter_by(user_id=shop.uid, source="courier").count() == 1
    card = lambda text, label: int(re.search(label + r'</div><div class="v">(\d+)<', text).group(1))
    home, matching = shop.get("/dashboard").text, shop.get("/reconcile").text
    for label, name, ids in (("Matched", "matched", {"SAME123456"}), ("Needs review", "review", {"MAYB123456", "MAYB223456"}),
                             ("No clear match", "unmatched", {"NONE123456", "NONE223456", "NONE323456"})):
        link, count = re.search(r'href="([^"]+)"><span class="grow">' + label + r"</span><b>(\d+)<", home).groups()
        assert link == f"/reconcile?status={name}#list" and int(count) == card(matching, label) == len(ids), label
        opened = shop.get(link).text.split("<tbody>")[1].split("</tbody>")[0]
        assert set(re.findall(r"(?:SAME|MAYB|NONE)\d{6}", opened)) == ids, label    # each line opens exactly those payments
    link, count = re.search(r'href="([^"]+)">Still waiting for your own wallet record: (\d+)<', home).groups()
    opened = shop.get(link).text.split("<tbody>")[1].split("</tbody>")[0]
    assert (link, count) == ("/reconcile?status=waiting#list", "1") and set(re.findall(r"(?:SAME|MAYB|NONE)\d{6}", opened)) == {"NONE323456"}
    assert matching.index('id="issues"') < matching.index("<table")                 # problems come first


def test_home_shows_five_tasks_and_links_to_the_rest(shop):
    """Home shows the five most urgent tasks. The full list has every one of them."""
    for n in range(6):
        shop.post("/expenses", data=dict(kind="due", category="Rent", amount="100", note=f"Bill {n}", on=today().isoformat()))
    shop.post("/inventory", data=dict(sku="S2", name="Old Mask", cost="100", price="200", stock="5", low="1", expires="2020-01-01"))
    home, full = shop.get("/dashboard").text, shop.get("/today").text
    tasks = home.split("Needs you now")[1].split("Start your shop")[0]
    assert tasks.count('class="todo') == 5 and full.count('class="todo"') == 7 and "See all (7)" in tasks
    assert tasks.index("Expired") < tasks.index("Bill due")                         # added last, but the most urgent


@needs("f01_orders")
def test_home_shows_the_same_money_as_the_other_pages(shop):
    import re
    order(shop, advance="700")                                                      # 2 x 500 = 1000, cost 600
    pay(shop, "HOME123456", "700")
    home, cash, report = (shop.get(page).text for page in ("/dashboard", "/cash", "/reports"))
    big = lambda label: re.search(label + r'</div><div class="big">([^<]+)<', home).group(1)
    small = lambda label: re.search(label + r'</small><div class="fw-semibold">([^<]+)<', home).group(1)
    card = lambda text, label: re.search(label + r'(?:</a>)?</div><div class="v">([^<]+)<', text).group(1)
    assert big("Available cash now") == card(cash, "Available cash now") == "৳700.00"
    assert big(f"Estimated profit, {today():%B %Y}") == card(report, "Estimated profit") != "৳700.00"
    assert small("Still due from customers now") == "৳300.00" and small("With couriers now") == "৳0.00"


@needs("f01_orders")
def test_home_of_a_new_shop_shows_the_first_steps(shop):
    home = shop.get("/dashboard").text
    assert "Start your shop" in home and "Last six months" not in home and "Nothing needs you" in home
    assert home.count('<span class="tag">Done</span>') == 1                          # the product is there already
    order(shop)
    home = shop.get("/dashboard").text
    assert "Start your shop" not in home and "Last six months" in home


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


@needs("f01_orders")
def test_safe_to_spend_leaves_out_what_must_be_paid(shop):
    order(shop)
    pay(shop, "SAFETOSPND", 1000)
    spend(shop, "Rent", "300", kind="due", on=(today() + timedelta(days=5)).isoformat())
    spend(shop, "Machine", "999", kind="due", on=(today() + timedelta(days=60)).isoformat())    # too far away to count
    row = guide(shop)["Safe to spend"]
    assert row["answer"] == "৳700.00" and "৳300.00 for bills" in row["reason"]
    assert "Your money guide" in shop.get("/dashboard").text and "৳700.00" in shop.get("/dashboard").text
    spend(shop, "Salary", "900", kind="due", on=today().isoformat())
    assert guide(shop)["Not enough for your bills"]["answer"] == "৳200.00 short"


@needs("f01_orders")
def test_break_even_and_goal(shop):
    order(shop)                                                       # sells 1000, cost 600: 40% is kept
    spend(shop, "Rent", "800")
    row = guide(shop)["Sales that cover your costs"]
    assert row["answer"] == "৳2,000.00 a month" and "৳1,000.00 more is needed" in row["reason"] and not row["good"]
    assert guide(shop)["Your profit goal"]["answer"] == "Not set"
    shop.post("/settings", data=dict(shop="Test", profit_goal="1000"))
    order(shop, qty=6)                                                # 3000 more sales: 1600 kept, minus 800 rent
    assert guide(shop)["Your profit goal"]["answer"] == "80% of ৳1,000.00" and guide(shop)["Sales that cover your costs"]["good"]


@needs("f01_orders")
def test_selling_below_cost_has_no_break_even(shop):
    order(shop, discount="500")                                       # sold for 500, cost 600
    assert guide(shop)["Sales that cover your costs"]["answer"] == "Not possible yet"


@needs("f04_fulfilment")
def test_stock_advice_needs_enough_sales(shop):
    assert "Buy again soon" not in guide(shop)
    o = order(shop, qty=6)
    assert "Buy again soon" not in guide(shop)                        # one day is too short to guess from
    o.created = o.created - timedelta(days=9)
    db.session.commit()
    status(shop, o, "confirmed")
    row = guide(shop)["Buy again soon"]                               # 6 in 10 days, 4 left
    assert row["answer"] == "Red Kurti: about 6 days left" and "14 more would last a month" in row["reason"]
    move = StockMove.query.filter_by(product_id=shop.pid).first()
    o.created, move.at = o.created - timedelta(days=80), move.at - timedelta(days=100)
    db.session.commit()
    row = guide(shop)["Money in slow stock"]
    product = db.session.get(Product, shop.pid)
    product.expires = today() - timedelta(days=1)
    db.session.commit()
    assert "Money in slow stock" not in guide(shop)                   # expired goods must not be sold cheaply
    assert row["answer"] == "৳3,000.00" and shop.get(f"/profit?pid={shop.pid}&discount=10").status_code == 200


@needs("f01_orders")
def test_backup_reminder(shop):
    order(shop)
    assert "backup" not in shop.get("/dashboard").text.lower()        # a new shop is not bothered
    db.session.get(User, shop.uid).created = now() - timedelta(days=9)
    db.session.commit()
    assert "never saved a backup" in shop.get("/dashboard").text
    assert shop.get("/backup").status_code == 200 and "never saved a backup" not in shop.get("/dashboard").text
    db.session.expire_all()
    Audit.query.filter_by(user_id=shop.uid, action="backup.download").one().at = now() - timedelta(days=8)
    db.session.commit()
    assert "Your last backup is 8 days old" in shop.get("/dashboard").text
