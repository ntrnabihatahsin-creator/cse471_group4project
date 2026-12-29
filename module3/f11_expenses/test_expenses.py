"""Tests of F11. Run them with:  python -m pytest module3/f11_expenses"""
from datetime import timedelta

from app import db
from common.core import now, today
from common.models import Expense, Order
from common.testing import figures_of, last, month_ago, needs, order, spend


@needs("f10_today")
def test_bill_counts_in_the_month_it_is_paid(shop):
    old = today() - timedelta(days=60)
    shop.post("/expenses", data=dict(kind="due", category="Rent", amount="700", on=old.isoformat()))
    assert "Bill due" in shop.get("/today").text
    bill = last(Expense, shop)
    shop.post(f"/expenses/{bill.id}", data=dict(act="pay"))
    assert last(Expense, shop).paid_on == today()
    assert "৳700.00" in shop.get("/reports").text


@needs("f01_orders")
def test_a_new_vat_rate_never_changes_old_orders(shop):
    from module3.f11_expenses.rules import keep_old_vat_rates
    from module3.f11_expenses.rules import vat_figures
    shop.post("/settings", data=dict(shop="Test", vat_rate="15"))
    old = order(shop)
    assert figures_of(shop, vat_figures)["charged"] == 130.43            # inside 1000 at 15%
    shop.post("/settings", data=dict(shop="Test", vat_rate="5"))
    assert figures_of(shop, vat_figures)["charged"] == 130.43
    order(shop)
    assert figures_of(shop, vat_figures)["charged"] == 178.05            # and 47.62 for the new one
    first = db.session.get(Order, old.id)
    first.vat_rate = None                                                # an order from before this column
    db.session.commit()
    keep_old_vat_rates()
    db.session.expire_all()
    assert db.session.get(Order, old.id).vat_rate == 5


@needs("f10_today")
def test_paying_a_bill_moves_cash_but_not_the_month_of_its_cost(shop):
    from common.core import month_bounds
    from module3.f08_profit.rules import profit_figures
    due = month_ago()
    spend(shop, "Rent", "800", kind="due", on=due.isoformat())
    bill, before, now_ = last(Expense, shop), month_bounds(f"{due:%Y-%m}"), month_bounds()
    assert figures_of(shop, profit_figures, *before)["profit"] == -800
    late = (today() + timedelta(days=1)).isoformat()
    assert "future date" in shop.post(f"/expenses/{bill.id}", data=dict(act="pay", on=late), follow_redirects=True).text
    shop.post(f"/expenses/{bill.id}", data=dict(act="pay", on=today().isoformat()))
    assert last(Expense, shop).paid_on == today() and last(Expense, shop).due_on == due
    assert figures_of(shop, profit_figures, *before)["profit"] == -800 and figures_of(shop, profit_figures, *now_)["profit"] == 0
    assert "The bill was due on" in shop.get(f"/expenses/{bill.id}").text


def test_expense_dates_vat_and_categories_are_checked(shop):
    tomorrow = (today() + timedelta(days=1)).isoformat()
    for kind in ("paid", "vat", "adjust"):
        spend(shop, "Rent", "500", kind=kind, on=tomorrow)
    spend(shop, "Rent", "115", vat_input="15.01")
    spend(shop, "Other", "50")
    assert last(Expense, shop) is None
    spend(shop, "Rent", "115", vat_input="15")
    assert last(Expense, shop).vat_input == 15
    spend(shop, "Rent", "500", kind="due", on=tomorrow)
    assert last(Expense, shop).kind == "due"
    spend(shop, "Other", "50", other="Photography")
    spend(shop, "Other", "60", other="photography")
    assert last(Expense, shop).category == "Photography"
    spend(shop, "rent", "70")
    assert last(Expense, shop).category == "Rent"
    assert 'value="Photography"' in shop.get(f"/expenses/{Expense.query.filter_by(user_id=shop.uid, amount=60).one().id}").text


def test_the_same_expense_twice_needs_a_yes(shop):
    count = lambda: Expense.query.filter_by(user_id=shop.uid).count()
    spend(shop, "Rent", "8000")
    page = shop.post("/expenses", data=dict(kind="paid", category="Rent", amount="8000")).text
    assert "one you already have" in page and "Save it anyway" in page and count() == 1
    spend(shop, "Rent", "8000", sure="yes")
    assert count() == 2
    spend(shop, "Salary", "8000", note="Rina")
    spend(shop, "Salary", "8000", note="Mina")                         # two people, not a mistake
    assert count() == 4


@needs("f10_today")
def test_monthly_bill_comes_back_once_until_it_is_stopped(shop):
    from datetime import date

    from module3.f11_expenses.rules import next_month
    rows = lambda: Expense.query.filter_by(user_id=shop.uid, category="Rent").order_by(Expense.due_on).all()
    spend(shop, "Rent", "8000", kind="due", on=month_ago(1).isoformat(), repeat="on")
    for _ in range(3):                                                  # opening pages never makes a second copy
        shop.get("/expenses"), shop.get("/dashboard")
    db.session.expire_all()
    dates = [e.due_on for e in rows()]
    assert dates[:2] == [month_ago(1), today().replace(day=1)] and len(set(dates)) == len(dates) <= 3
    assert [bool(e.repeat_day) for e in rows()] == [False] * (len(dates) - 1) + [True]
    shop.post(f"/expenses/{rows()[-1].id}", data=dict(act="delete"))
    shop.get("/expenses")
    assert len(rows()) == len(dates) - 1
    spend(shop, "Salary", "100", kind="due", on=(today() - timedelta(days=400)).isoformat(), repeat="on")
    assert not Expense.query.filter_by(user_id=shop.uid, category="Salary").first()
    assert next_month(date(2027, 1, 31), 31) == date(2027, 2, 28) and next_month(date(2027, 2, 28), 31) == date(2027, 3, 31)
    assert next_month(date(2026, 12, 5), 5) == date(2027, 1, 5)


@needs("f01_orders", "f10_today")
def test_vat_of_each_month_is_paid_oldest_first(shop):
    from module3.f10_today.rules import action_items
    from module3.f11_expenses.rules import vat_months
    shop.post("/settings", data=dict(shop="Test", vat_rate="25", vat_day="15"))
    old, new = order(shop), order(shop)                                  # 200 VAT in each
    db.session.get(Order, old.id).created = now().replace(year=month_ago().year, month=month_ago().month, day=10)
    db.session.commit()
    spend(shop, "VAT", "150", kind="vat")
    first, second = figures_of(shop, vat_months)
    assert (first["start"], first["paid"], first["left"]) == (month_ago(1), 150, 50)
    assert first["due_on"] == today().replace(day=15) and second["left"] == 200
    tasks = [t for t in figures_of(shop, action_items, 31) if t["kind"] == "VAT deadline"]
    assert len(tasks) == 1 and tasks[0]["amount"] in (50, 250) and f"{month_ago():%B %Y}" in tasks[0]["text"]
    assert "VAT by month" in shop.get("/expenses").text


def test_expenses_search_month_and_totals(shop):
    spend(shop, "Rent", "800", note="Storage room", on=month_ago().isoformat())
    spend(shop, "Transport", "90", note="CNG")
    spend(shop, "Transport", "60", note="Rickshaw")
    found = shop.get("/expenses?search=storage").text
    assert "Storage room" in found and "Rickshaw" not in found
    page = shop.get(f"/expenses?month={month_ago():%Y-%m}").text
    assert "Storage room" in page and "Rickshaw" not in page and "৳800.00" in page
    assert "৳150.00" in shop.get("/expenses").text and shop.get("/expenses?month=bad-one&search=%25").status_code == 200
