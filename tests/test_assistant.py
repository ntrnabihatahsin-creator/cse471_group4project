"""The shop assistant must show the same figures as the pages, keep customers private and never change a record."""
import json
from datetime import timedelta

import pytest
from flask import g
from common.loader import is_on

if not is_on("assistant") or not is_on("f10_today"):
    pytest.skip("Ask AI starts when the features it reads are merged", allow_module_level=True)

from common import apis, assistant
from common.core import BadInput, month_bounds, now, tk, today
from common.models import Expense, Installment, Order, Payment, Product, Purchase, Supplier, SupplierPayment, User
from common.testing import deliver, everything, order, pay, Reply, says, status
from module3.f10_today.rules import action_items
from module3.f11_expenses.rules import vat_deadline
from module3.f12_reports.rules import report_figures

from app import app, db


def ask(shop, topic, *args):
    """Run one function as this shop's owner, and return its rows as {label: text}."""
    db.session.expire_all()
    g.user = db.session.get(User, shop.uid)
    answer = getattr(assistant, topic)(*args)
    assert set(answer) == {"title", "rows", "note"}
    assert len(dict(answer["rows"])) == len(answer["rows"])                       # no label hides another one
    return dict(answer["rows"])


def due_in(o, days):
    o.promised = today() + timedelta(days=days)
    db.session.commit()


def refund(shop, o, amount):
    db.session.add(Payment(user_id=shop.uid, order_id=o.id, direction="out", amount=amount, status="confirmed", verified=True, held=False, paid_at=now()))
    db.session.commit()


# ---------------------------------------------------------------- customer dues
def test_dues_agree_with_the_collections_page(shop):
    due_in(order(shop, qty=1), -40)                                               # 500 late
    due_in(order(shop, qty=2), 0)                                                 # 1000 today, the same customer
    due_in(order(shop, qty=1, phone="01822222222"), 5)                            # 500 later, another customer
    rows = ask(shop, "customer_dues")
    assert rows["Customers owe you"] == "৳2,000.00" and rows["Customers who owe"] == "2"
    assert rows["Late in total"] == "৳500.00"
    assert rows["30+ days late"] == "৳500.00 in 1 payment" and rows["Due today"] == "৳1,000.00 in 1 payment"
    page = shop.get("/collections").text
    for name in ("30+ days late", "Due today", "Upcoming"):
        assert f"{name} · {rows[name].split(' ')[0]}" in page


def test_paid_and_cancelled_orders_are_not_due(shop):
    o = order(shop, qty=1)
    pay(shop, "PAID123456", 500)
    status(shop, order(shop, qty=1, phone="01822222222"), "cancelled")
    assert db.session.get(Order, o.id).due == 0
    rows = ask(shop, "customer_dues")
    assert rows == {"Customers owe you": "৳0.00", "Customers who owe": "0", "Late in total": "৳0.00"}


def test_each_installment_counts_as_one_payment(shop):
    o = order(shop, qty=2)
    db.session.add_all([Installment(order_id=o.id, due_on=today() - timedelta(days=3), amount=400),
                        Installment(order_id=o.id, due_on=today() + timedelta(days=27), amount=600)])
    db.session.commit()
    rows = ask(shop, "customer_dues")
    assert rows["1 to 7 days late"] == "৳400.00 in 1 payment" and rows["Upcoming"] == "৳600.00 in 1 payment"
    assert rows["Customers owe you"] == "৳1,000.00" and rows["Customers who owe"] == "1"


def test_dues_say_what_is_still_with_the_courier(shop):
    due_in(order(shop, qty=1, phone="01822222222"), -2)                           # 500 late, nothing sent yet
    assert "Of this, still with the courier" not in ask(shop, "customer_dues")
    o = order(shop, qty=2)
    for new in ("confirmed", "packed"):
        status(shop, o, new)
    due_in(status(shop, o, "dispatched", courier="Pathao", cod="1000"), -2)       # 1000 late, but the parcel is on its way
    rows = ask(shop, "customer_dues")
    assert rows["Late in total"] == "৳1,500.00"                                   # the same total as the Collections page
    assert rows["Of this, still with the courier"] == "৳1,000.00, of which ৳1,000.00 is late"
    assert "usually paid on delivery" in assistant.customer_dues()["note"]


# ---------------------------------------------------------------- low stock
def test_low_stock_counts_reserved_pieces_like_the_other_pages(shop):
    assert ask(shop, "low_stock") == {"Products running low": "0"}
    status(shop, order(shop, qty=7), "confirmed")                                 # 10 on the shelf, 7 reserved
    assert ask(shop, "low_stock") == {"Products running low": "1", "Red Kurti (A1)": "3 available, low level 3"}
    assert "Low: 3" in shop.get("/inventory").text
    assert [i["text"] for i in action_items() if i["kind"] == "Low stock"] == ["Red Kurti: 3 available"]


def test_low_stock_lists_the_fewest_first_and_says_when_it_stops(shop):
    db.session.add_all([Product(user_id=shop.uid, sku=f"B{n}", name="Mug", stock=n, low=100) for n in range(25)])
    db.session.add(Product(user_id=shop.uid, sku="OLD", name="Archived", stock=0, low=5, active=False))
    db.session.commit()
    rows = ask(shop, "low_stock")
    assert rows.pop("Products running low") == "25"                               # the real number, not only the listed ones
    assert list(rows) == [f"Mug (B{n})" for n in range(20)]
    assert "Only the 20 lowest are listed" in assistant.low_stock()["note"]


# ---------------------------------------------------------------- monthly profit
def test_profit_agrees_with_the_report_and_adds_up(shop):
    deliver(shop, order(shop, qty=2))
    db.session.add_all([Expense(user_id=shop.uid, kind="paid", category="Advertising", amount=100, paid_on=today()),
                        Expense(user_id=shop.uid, kind="paid", category="Rent", amount=50, paid_on=today())])
    db.session.commit()
    rows, figures = ask(shop, "monthly_profit"), report_figures(*month_bounds())
    assert rows["Orders"] == "1" and rows["Sales"] == "৳1,000.00" and rows["Advertising"] == "৳100.00"
    assert rows["Estimated profit"] == tk(figures["profit"]) and rows["Estimated profit"] in shop.get("/reports").text
    shown = [rows[label] for label in assistant.COSTS.values() if label in rows]
    assert len(shown) == len(figures["costs"])                                    # no cost is left out of the box
    numbers = [float(text.replace("৳", "").replace(",", "")) for text in shown]
    assert tk(1000 - sum(numbers)) == rows["Estimated profit"]


def test_profit_of_an_earlier_month_and_the_one_before(shop):
    o = order(shop, qty=1)
    o.created = o.created.replace(year=today().year - 1, month=3, day=10)
    db.session.commit()
    year = today().year - 1
    march, april = ask(shop, "monthly_profit", f"{year}-03"), ask(shop, "monthly_profit", f"{year}-04")
    assert march["Sales"] == april[f"Sales in March {year}"] == "৳500.00"
    assert march["Estimated profit"] == april[f"Estimated profit in March {year}"] and april["Sales"] == "৳0.00"
    assert "not over yet" not in assistant.monthly_profit(f"{year}-03")["note"]
    assert "not over yet" in assistant.monthly_profit()["note"]


@pytest.mark.parametrize("month", ["2026", "2026-13", "December", "9999-12", "0001-01", "2026-12-01", "' OR 1=1", 202612])
def test_a_wrong_month_is_refused_and_not_guessed(shop, month):
    with pytest.raises(BadInput):
        ask(shop, "monthly_profit", month)


def test_profit_says_which_orders_count(shop):
    order(shop, qty=1)
    status(shop, order(shop, qty=1, phone="01822222222"), "cancelled")
    assert ask(shop, "monthly_profit")["Orders"] == "1"
    assert "cancelled and returned ones do not" in assistant.monthly_profit()["note"]


def test_the_report_also_shows_the_money_that_moved(shop):
    o = deliver(shop, order(shop, qty=2))
    db.session.add(Expense(user_id=shop.uid, kind="paid", category="Rent", amount=50, paid_on=today()))
    db.session.commit()
    pay(shop, "MOVE123456", 300)
    refund(shop, o, 60)
    supplier = Supplier(user_id=shop.uid, name="Karim Textiles")
    db.session.add(supplier)
    db.session.flush()
    purchase = Purchase(user_id=shop.uid, supplier_id=supplier.id)
    db.session.add(purchase)
    db.session.flush()
    db.session.add(SupplierPayment(user_id=shop.uid, purchase_id=purchase.id, amount=70, paid_on=today()))
    db.session.commit()
    rows, figures = ask(shop, "monthly_profit"), report_figures(*month_bounds())
    assert rows["Cash received"] == tk(figures["cash"]) == "৳300.00" and rows["Expenses paid"] == "৳50.00" and rows["Refunds paid"] == "৳60.00"
    assert rows["Paid to suppliers"] == "৳70.00"


# ---------------------------------------------------------------- cash, VAT and matching
def test_cash_agrees_with_the_cash_page(shop):
    db.session.get(User, shop.uid).opening_cash = 5000
    db.session.add(Expense(user_id=shop.uid, kind="paid", category="Rent", amount=200, paid_on=today()))
    db.session.commit()
    o = deliver(shop, order(shop, qty=2))                                         # the courier collected 700
    refund(shop, o, 60)
    rows, page = ask(shop, "cash_position"), shop.get("/cash").text
    assert rows["Available cash now"] == "৳4,740.00" and rows["With couriers now"] == "৳700.00"
    assert rows["Refunds sent, all time"] == "৳60.00" and rows["Courier fees, all time"] == "৳0.00"
    assert all(f'<div class="v">{amount}</div>' in page for amount in rows.values())


def test_vat_agrees_with_the_pages_and_always_carries_the_warning(shop):
    user = db.session.get(User, shop.uid)
    user.vat_rate, user.vat_day = 25, 15
    old = order(shop, qty=1)
    old.created = old.created.replace(year=today().year - 1, month=3, day=10)     # 500 last year, so VAT 100
    order(shop, qty=2, phone="01822222222")                                       # 1000 this month, so VAT 200
    db.session.add_all([Expense(user_id=shop.uid, kind="paid", category="Cloth", amount=300, vat_input=30, paid_on=today()),
                        Expense(user_id=shop.uid, kind="adjust", category="VAT", amount=10, paid_on=today()),
                        Expense(user_id=shop.uid, kind="vat", category="VAT", amount=50, paid_on=today())])
    db.session.commit()
    rows, page = ask(shop, "vat_estimate"), shop.get("/expenses").text
    assert rows["VAT payable since the shop began"] == "৳230.00" and rows["Adjustments"] == "৳10.00" and rows["Charged in sales"] == "৳300.00"
    assert rows[f"VAT of {today():%B %Y}, before what you sent"] == "৳180.00" and "৳180.00" in shop.get("/reports").text
    assert all(rows[label] in page for label in ("Charged in sales", "Input VAT", "Already remitted", "VAT payable since the shop began"))
    assert rows["Next VAT date"] == f"{vat_deadline():%d %B %Y}"
    assert assistant.vat_estimate()["note"].startswith("Estimate only, not tax advice.")


def test_vat_without_a_rate_gives_no_figures(shop):
    order(shop, qty=2)
    db.session.get(User, shop.uid).vat_rate = 0
    db.session.commit()
    assert ask(shop, "vat_estimate") == {"VAT rate": "Not set"}
    assert "Estimate only, not tax advice." in assistant.vat_estimate()["note"]


def test_matching_agrees_with_the_matching_page(shop):
    order(shop, qty=2)
    pay(shop, "GOOD123456", 1000)
    pay(shop, "ODD1234567", 77, sender="01999999999", source="customer")
    pay(shop, "ODD7654321", 88, sender="01888888888")
    rows, page = ask(shop, "payment_matching"), shop.get("/reconcile").text
    assert rows["Payments from customers"] == "3"
    assert sum(int(rows[label]) for label in ("Matched", "Still to check")) == 3
    assert int(rows["Needs review"]) + int(rows["No clear match"]) == int(rows["Still to check"])
    shown = [part.split("</div>")[0] for part in page.split('<div class="v">')[1:4]]
    assert shown == [rows["Matched"], rows["Needs review"], rows["No clear match"]]
    assert f"Does not add up ({rows['Problems that do not add up']})" in page
    assert rows["Not in your own wallet record yet"] == "1"


# ---------------------------------------------------------------- safety
TOPICS = tuple(assistant.TOPICS)


def test_customers_stay_private_and_nothing_is_saved(shop):
    o = order(shop, qty=8, address="House 5, Mirpur")
    due_in(status(shop, o, "confirmed"), -2)
    pay(shop, "SECRET1234", 100, source="customer")
    db.session.get(User, shop.uid).vat_rate = 15
    db.session.commit()
    before = everything()
    for topic in TOPICS:
        ask(shop, topic)
        text = str(getattr(assistant, topic)())
        for secret in ("Ayesha", "01711111111", "Mirpur", o.code, "SECRET1234", "@test.example"):
            assert secret not in text
        assert not (db.session.new or db.session.dirty or db.session.deleted)
    assert everything() == before                                                 # no rollback first: it would hide an unsaved row


def test_one_shop_never_sees_another(shop):
    status(shop, order(shop, qty=9), "confirmed")
    pay(shop, "MINE123456", 100, sender="01999999999")
    other = app.test_client()
    other.post("/register", data=dict(shop="Other", email=f"other{shop.uid}@test.example", password="password1"))
    other.uid = User.query.order_by(User.id.desc()).first().id
    assert other.uid != shop.uid
    assert ask(other, "customer_dues")["Customers owe you"] == "৳0.00"
    assert ask(other, "low_stock") == {"Products running low": "0"}
    assert ask(other, "monthly_profit")["Sales"] == "৳0.00"
    db.session.get(User, other.uid).vat_rate = 15
    db.session.commit()
    assert ask(other, "cash_position")["Available cash now"] == ask(other, "vat_estimate")["Charged in sales"] == "৳0.00"
    assert set(ask(other, "payment_matching").values()) == {"0"}
    assert ask(shop, "customer_dues")["Customers owe you"] == "৳4,500.00"         # and the first shop still sees its own


# ---------------------------------------------------------------- the agent, with a fake Gemini


def call_for(name, given=None, id="c1"):
    return {"type": "function_call", "id": id, "name": name, "arguments": given or {}, "signature": "keep-me"}


def question(shop, text="How much do customers owe me?"):
    reply = shop.post("/assistant", data=dict(question=text), follow_redirects=True)
    assert reply.status_code == 200
    return reply.text


def test_the_ai_chooses_a_function_and_our_code_gives_the_figures(shop, gemini):
    due_in(order(shop, qty=2, address="House 5, Mirpur"), -2)
    thought = {"type": "thought", "signature": "abc"}
    sent = gemini([thought, call_for("customer_dues")], [says("Customers owe you **৳1,000.00**, and it is late.")])
    page = question(shop)
    assert "Customers owe you ৳1,000.00, and it is late." in page and "Written by AI" in page
    assert "<b>৳1,000.00</b>" in page and "not tax or legal advice" in page
    first, second = sent
    assert first["store"] is False and first["input"][0]["content"][0]["text"] == "How much do customers owe me?"
    assert {tool["name"] for tool in first["tools"]} == set(assistant.TOPICS)
    assert second["input"][1:3] == [thought, call_for("customer_dues")]           # its own steps go back unchanged
    result = second["input"][3]
    assert result["type"] == "function_result" and result["call_id"] == "c1" and result["name"] == "customer_dues"
    assert "৳1,000.00" in result["result"][0]["text"]
    for secret in ("Ayesha", "01711111111", "Mirpur", "@test.example"):
        assert secret not in json.dumps(sent, ensure_ascii=False)


@pytest.mark.parametrize("text", ["Customers owe you ৳1,001.00.", "That is 100% of your sales.", "গ্রাহকদের বাকি ৳২,০০০।", "About 1k.",
                                  "Customers owe you ৳1,000 lakh.", "1% of your dues are late.", f"{today().year} customers owe you."])
def test_a_number_that_is_not_in_the_figures_is_never_shown(shop, gemini, text):
    due_in(order(shop, qty=2), -2)
    gemini([call_for("customer_dues")], [says(text)])
    page = question(shop)
    assert text not in page and "Written by AI" not in page
    assert "not in the figures" in page and "<b>৳1,000.00</b>" in page           # our own figures stay


def test_the_same_number_written_in_another_way_is_fine(shop, gemini):
    due_in(order(shop, qty=2), -2)
    gemini([call_for("customer_dues")], [says("গ্রাহকদের কাছে ৳১,০০০ বাকি।")])
    assert "গ্রাহকদের কাছে ৳১,০০০ বাকি।" in question(shop)


def test_a_guess_without_any_function_is_not_shown(shop, gemini):
    gemini([says("Your VAT is ৳5,000.")])
    assert "৳5,000" not in question(shop, "What is my VAT?")
    gemini([says("No customers owe you anything.")])                              # no digits, but nothing was read either
    page = question(shop)
    assert "No customers owe you" not in page and "I do not have that information." in page and "Written by AI" not in page


def test_a_loss_is_never_explained_as_a_profit(shop, gemini):
    o = order(shop, qty=2)
    shop.post("/expenses", data=dict(category="Advertising", amount="5000", paid_on=f"{today()}"))
    figure = ask(shop, "monthly_profit")["Estimated profit"]
    assert figure.startswith("-৳"), figure
    gemini([call_for("monthly_profit")], [says(f"Your estimated profit is {figure[1:]}.")])
    page = question(shop, "Profit?")
    assert "Written by AI" not in page and "left out a minus sign" in page and f"<b>{figure}</b>" in page
    for good in (f"You made a loss of {figure[1:]}.", f"Your estimated profit is {figure}."):
        gemini([call_for("monthly_profit")], [says(good)])
        assert good in question(shop, "Profit?")


def test_the_vat_warning_is_shown_whatever_the_ai_says(shop, gemini):
    db.session.get(User, shop.uid).vat_rate = 25
    order(shop, qty=2)
    db.session.commit()
    gemini([call_for("vat_estimate")], [says("You must pay ৳200.00.")])
    page = question(shop, "How much VAT?")
    assert "You must pay ৳200.00." in page and "Estimate only, not tax advice." in page


def test_the_ai_can_ask_for_two_functions_and_a_month(shop, gemini):
    month = f"{today():%Y-%m}"
    sent = gemini([call_for("low_stock"), call_for("monthly_profit", {"month": month}, "c2")], [says("Nothing is running low.")])
    page = question(shop, "Stock and profit?")
    assert "Low stock" in page and f"Profit in {today():%B %Y}" in page
    assert [step["call_id"] for step in sent[1]["input"] if step["type"] == "function_result"] == ["c1", "c2"]


@pytest.mark.parametrize("name, given", [("delete_everything", {}), ("read_month", {"text": "x"}), ("__import__", {}), (None, None),
                                         ("monthly_profit", {"month": "2026-13"}), ("monthly_profit", {"month": ["x"]})])
def test_a_wrong_request_from_the_ai_is_refused(shop, gemini, name, given):
    before = everything()
    sent = gemini([call_for(name, given)], [says("I do not have that information.")])
    page = question(shop)
    assert "From your records" not in page and "I do not have that information." in page
    assert "error" in sent[1]["input"][2]["result"][0]["text"]
    assert everything() == before


def test_the_agent_stops_after_a_few_steps(shop, gemini):
    sent = gemini(*[[call_for("low_stock")]] * 10)
    page = question(shop)
    assert len(sent) == assistant.TURNS and "too many steps" in page and "Products running low" in page


@pytest.mark.parametrize("reply, message", [(Reply(code=429), "limit reached"), (Reply(code=401), "refused access"), (Reply(code=500), "error 500"),
                                            ([], "gave no answer"), ([{"type": "model_output"}], "gave no answer")])
def test_when_gemini_fails_the_figures_stay_and_the_site_works(shop, gemini, reply, message):
    due_in(order(shop, qty=2), -2)
    gemini([call_for("customer_dues")], reply)
    page = question(shop)
    assert message in page and "<b>৳1,000.00</b>" in page
    assert shop.get("/dashboard").status_code == 200


def test_when_gemini_is_busy_it_is_asked_once_more(shop, gemini, monkeypatch):
    waits = []
    monkeypatch.setattr(apis.time, "sleep", waits.append)
    sent = gemini(Reply(code=503), [call_for("low_stock")], [says("Nothing is running low.")])
    assert "Nothing is running low." in question(shop) and len(sent) == 3 and sent[0] == sent[1] and waits == [2]
    sent = gemini(Reply(code=503), Reply(code=503))
    assert "Gemini is busy. Please try again in a minute." in question(shop) and len(sent) == 2


def test_an_email_is_never_sent_twice_when_the_service_is_busy(monkeypatch):
    sent = []
    monkeypatch.setattr(apis.requests, "request", lambda *a, **k: sent.append(1) or Reply(code=503))
    monkeypatch.setenv("BREVO_API_KEY", "test-key")
    monkeypatch.setenv("BREVO_SENDER", "shop@test.example")
    with pytest.raises(apis.ApiError):
        apis.send_email("a@test.example", "Hi", "Hi")
    assert len(sent) == 1


def test_phone_numbers_and_emails_in_a_question_are_not_sent(shop, gemini):
    sent = gemini([says("I do not have that information.")])
    question(shop, "Does 01711-111 111 or +8801822222222 or a.b@mail.com owe over 5000 in 2026-12?")
    assert sent[0]["input"][0]["content"][0]["text"] == "Does [removed] or [removed] or [removed] owe over 5000 in 2026-12?"
    for phone in ("01711 - 111111", "017.1111.1111", "(017) 11111111", "+880 (1711) 111111", "০১৭১১১১১১১১"):
        sent = gemini([says("No.")])
        question(shop, f"Does {phone} owe me?")
        assert not assistant.numbers(sent[0]["input"][0]["content"][0]["text"]), phone


def test_the_page_without_a_key_a_question_or_a_sign_in(shop, monkeypatch):
    monkeypatch.setattr(apis.requests, "request", lambda *a, **k: pytest.fail("nothing may be sent"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert "not connected yet" in shop.get("/assistant").text and "not connected" in question(shop)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert "not connected yet" not in shop.get("/assistant").text and "Please type a question" in question(shop, "  ")
    assert "too long" in question(shop, "x" * 301)
    assert "/login" in app.test_client().post("/assistant", data=dict(question="Hi")).location


def test_text_from_the_ai_cannot_add_code_to_the_page(shop, gemini):
    gemini([call_for("low_stock")], [says("<script>alert()</script> <a href='https://bad.example'>click</a>")])
    page = question(shop)
    assert "<script>alert" not in page and "<a href='https://bad" not in page and "&lt;script&gt;" in page
