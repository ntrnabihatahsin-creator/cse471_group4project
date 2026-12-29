"""F11 Expenses and VAT records. VAT uses the shop's own rate and is guidance, not tax advice."""
from calendar import monthrange
from datetime import timedelta

from flask import flash, g, redirect, render_template, request, url_for

from common.core import app, audit, BadInput, day, db, f, mine, money, month_bounds, owner, q, search_words, tk, today
from common.models import Expense, Product
from module3.f11_expenses.rules import HIGHEST_VAT, roll_bills, vat_deadline, vat_figures, vat_inside, vat_months

KINDS = {"paid": "Paid", "due": "Bill due", "vat": "VAT remitted", "adjust": "VAT adjustment"}
CATEGORIES = ["Advertising", "Rent", "Salary", "Internet", "Electricity", "Packaging materials", "Transport"]     # and "Other"


def chosen_category(kind):
    if kind in ("vat", "adjust"):
        return "VAT"
    name = f("category", limit=40)
    if name == "Other":
        name = f("other", limit=40)
    if not name:
        raise BadInput("Choose a category. For Other, write its name.")
    known = CATEGORIES + [row[0] for row in db.session.query(Expense.category).filter_by(user_id=g.user.id).distinct()]
    return next((old for old in known if old and old.lower() == name.lower()), name)      # "rent" and "Rent" are the same


def paid_day(chosen):
    if chosen > today():
        raise BadInput("A payment cannot have a future date. Choose the type Bill due for something you will pay later.")
    return chosen


def fill(expense):
    kind = f("kind") if f("kind") in KINDS else "paid"
    expense.category, expense.kind, expense.note = chosen_category(kind), kind, f("note", limit=120)
    expense.amount = money("amount", low=None if kind == "adjust" else 0.01, blank=None)      # only an adjustment may be negative
    cost = kind in ("paid", "due")
    expense.vat_input = money("vat_input", "Input VAT") if cost else 0
    most = vat_inside(expense.amount, max(HIGHEST_VAT, g.user.vat_rate or 0)) if cost else 0
    if expense.vat_input > most:
        raise BadInput(f"Input VAT cannot be more than {tk(most)} for this amount. Copy it from the VAT receipt.")
    expense.product_id = mine(Product, f("product")).id if f("product") else None
    chosen = day("on") or today()
    if kind == "due":
        expense.due_on, expense.paid_on = chosen, None
    else:
        expense.due_on, expense.paid_on = (day("bill_date") or expense.due_on) if kind == "paid" else None, paid_day(chosen)
    if cost and f("repeat") == "on":
        if expense.cost_day < today() - timedelta(days=366):
            raise BadInput("Only a cost of the last 12 months can repeat.")
        expense.repeat_day = expense.repeat_day or expense.cost_day.day
        if kind == "due":                                          # a new due date is also the new day for the next months
            expense.repeat_day = max(chosen.day, expense.repeat_day) if chosen.day == monthrange(chosen.year, chosen.month)[1] else chosen.day
    else:
        expense.repeat_day = 0


def same_expense(new):
    """An expense that looks like the new one: the same day, or a bill of that month which still waits."""
    if new.kind not in ("paid", "due"):
        return None
    for old in q(Expense).filter_by(category=new.category, amount=new.amount).filter(Expense.kind.in_(["paid", "due"])):
        if new.note and old.note != new.note:
            continue
        if old.cost_day == new.cost_day or (old.kind == "due" and f"{old.due_on:%Y-%m}" == f"{new.cost_day:%Y-%m}"):
            return old
    return None


def expenses_page(typed=None, same=None):
    """typed and same: a new expense that looks like one already saved, so the owner must say yes."""
    search, like = search_words()
    text = request.args.get("month", "")
    month = f"{month_bounds(text)[0]:%Y-%m}" if len(text) == 7 else ""
    start, end = month_bounds(month)                               # without a choice, the totals are for this month
    cost_day = db.case((Expense.kind.in_(["vat", "adjust"]), Expense.paid_on), else_=db.func.coalesce(Expense.due_on, Expense.paid_on))
    rows, inside = q(Expense).filter(Expense.kind != "due"), db.and_(cost_day >= start, cost_day < end)
    if month:
        rows = rows.filter(inside)
    if search:
        rows = rows.filter(db.or_(Expense.category.ilike(like, escape="\\"), Expense.note.ilike(like, escape="\\")))
    total = db.func.sum(Expense.amount)
    totals = [(name, float(amount)) for name, amount in db.session.query(Expense.category, total).filter(
        Expense.user_id == g.user.id, Expense.kind.in_(["paid", "due"]), inside).group_by(Expense.category).order_by(total.desc())]
    return render_template("expenses.html", typed=typed, same=same, search=search, month=month, totals=totals, totals_month=f"{start:%Y-%m}",
                           bills=q(Expense).filter_by(kind="due").order_by(Expense.due_on).all(),
                           page=rows.order_by(Expense.paid_on.desc(), Expense.id.desc()).paginate(per_page=25, error_out=False),
                           vat=vat_figures(), months=vat_months()[::-1], deadline=vat_deadline(), KINDS=KINDS, CATEGORIES=CATEGORIES,
                           products=q(Product).filter_by(active=True).order_by(Product.name).all())


@app.route("/expenses", methods=["GET", "POST"])
@owner
def expenses():
    if request.method == "POST":
        expense = Expense(user_id=g.user.id)
        fill(expense)
        same = same_expense(expense)
        if same and f("sure") != "yes":
            return expenses_page(expense, same)                    # nothing is saved yet
        db.session.add(expense)
        audit("expense.add", f"{expense.category} {tk(expense.amount)}")
        db.session.commit()
        roll_bills()
        flash("Saved.", "success")
        return redirect(url_for("expenses"))
    roll_bills()
    return expenses_page()


@app.route("/expenses/<int:id>", methods=["GET", "POST"])
@owner
def expense_edit(id):
    expense = mine(Expense, id)
    if request.method == "POST":
        act = f("act")
        if act == "pay":
            if expense.kind != "due":
                raise BadInput("This bill is already paid.")
            expense.paid_on, expense.kind = paid_day(day("on") or today()), "paid"      # cash leaves today, the cost stays in its month
            audit("expense.pay", f"{expense.category} {tk(expense.amount)}")
        elif act == "delete":
            audit("expense.delete", f"{expense.category} {tk(expense.amount)} {expense.paid_on or expense.due_on}")
            db.session.delete(expense)
        else:
            old = expense.amount
            fill(expense)
            audit("expense.edit", f"{expense.category} {tk(old)} -> {tk(expense.amount)}")
        db.session.commit()
        roll_bills()
        flash("Saved.", "success")
        return redirect(url_for("expenses"))
    return render_template("expense_edit.html", e=expense, KINDS=KINDS, CATEGORIES=CATEGORIES,
                           products=q(Product).filter_by(active=True).order_by(Product.name).all())
