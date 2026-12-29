"""F10 Action center: the Home page, the full Today list and the emails."""
from flask import flash, g, redirect, render_template, url_for
from markupsafe import escape

from common.apis import ApiError, send_email
from common.core import app, db, many, month_bounds, month_name, now, owner, previous_month, q, tk, today
from common.models import Audit, Product, SentMail
from common.rules import all_orders
from module2.f05_matching.rules import match_rows
from module3.f08_profit.rules import profit_figures
from module3.f09_cash.rules import cash_figures
from module3.f10_today.rules import action_items, money_guide
from module3.f11_expenses.rules import roll_bills
from module3.f12_reports.rules import insights, report_figures, trend


@app.route("/today")
@owner
def today_page():
    return render_template("today.html", items=action_items(), mail=q(SentMail).order_by(SentMail.id.desc()).limit(5).all())


@app.route("/dashboard")
@owner
def dashboard():
    """Home: the money, the five most urgent tasks, then the chart and the payments."""
    roll_bills()                                                   # monthly costs, such as rent
    start, end = month_bounds()
    orders = all_orders()
    payments, matching = match_rows(orders)
    tasks, cash, report = action_items(), cash_figures(), report_figures(start, end)
    guide = money_guide(orders, cash, report, profit_figures(*month_bounds(previous_month(start))))
    return render_template("dashboard.html", cash=cash, report=report, guide=guide, month=f"{start:%B %Y}",
                           expected=sum(o.due for o in orders), tasks=tasks[:5], total=len(tasks), trend=trend(),
                           matching=matching, waiting=sum(not row["p"].verified for row in payments),
                           started=bool(orders or payments), backup_due=backup_due(bool(orders)), products=q(Product).filter_by(active=True).count())


def backup_due(has_orders):
    """How long ago the last backup was, when that is more than 7 days. The demo shop needs none."""
    if g.user.is_demo or not has_orders:
        return ""
    last = q(Audit).filter_by(action="backup.download").order_by(Audit.id.desc()).first()
    days = (now() - (last.at if last else g.user.created)).days
    if days <= 7:
        return ""
    return f"Your last backup is {many(days, 'day')} old." if last else "You have never saved a backup of your shop."


# ---------------------------------------------------------------- emails
def table(rows):
    cells = "".join(f"<tr><td style='padding:6px 12px 6px 0'>{escape(a)}</td><td align='right'><b>{escape(b)}</b></td></tr>"
                    for a, b in rows)
    return f"<table style='font-family:sans-serif;border-collapse:collapse'>{cells}</table>"


def alert_email(items):
    rows = [(f"{i['kind']}: {i['text']}", tk(i["amount"]) if i["amount"] else "") for i in items[:40]]
    return f"<h2>{escape(g.user.shop)}: {many(len(items), 'task')} for you</h2>" + table(rows)


def monthly_email(start, end):
    """One page: every figure stands alone."""
    figures, before = report_figures(start, end), report_figures(*month_bounds(previous_month(start)))
    rows = [("Sales", figures["sales"]), ("Cash received", figures["cash"]), ("Expenses paid", figures["expenses"]),
            ("Paid to suppliers", figures["suppliers"]), ("Refunds paid", figures["refunds"]),
            ("Estimated profit", figures["profit"]), ("Still unpaid by customers", figures["outstanding"]),
            ("VAT of the month (guidance only)", figures["vat"]), ("Profit after VAT", figures["after_vat"])]
    tips = "".join(f"<li>{escape(text)}</li>" for text, _ in insights(figures, before, month_name(previous_month(start))))
    return f"<h2>{escape(g.user.shop)}: {start:%B %Y}</h2>" + table([(a, tk(b)) for a, b in rows]) + f"<ul>{tips}</ul>"


def send_once(kind, period, subject, html):
    """Send, and remember it, so the same email never goes out twice."""
    if q(SentMail).filter_by(kind=kind, period=period, ok=True).first():
        return False
    try:
        send_email(g.user.notify_email, subject, html)
        ok, result = True, "Sent to " + g.user.notify_email
    except ApiError as error:
        ok, result = False, str(error)
    db.session.add(SentMail(user_id=g.user.id, kind=kind, period=period, ok=ok, result=result[:200], at=now()))
    db.session.commit()
    return ok


@app.route("/today/email/<kind>", methods=["POST"])
@owner
def email_now(kind):
    if g.user.is_demo or not g.user.notify_email:
        flash("Add your email address in Settings of your own shop first.", "warning")
        return redirect(url_for("today_page"))
    if q(SentMail).filter_by(kind="manual", period=f"{today()}").count() >= 5:
        flash("You can send 5 emails by hand each day.", "warning")
        return redirect(url_for("today_page"))
    start, end = month_bounds(previous_month(today().replace(day=1)))
    try:
        if kind == "monthly":
            send_email(g.user.notify_email, f"ReconcileX report for {start:%B %Y}", monthly_email(start, end))
        else:
            send_email(g.user.notify_email, "ReconcileX: what needs you today", alert_email(action_items()))
        db.session.add(SentMail(user_id=g.user.id, kind="manual", period=f"{today()}", ok=True, result="Sent to " + g.user.notify_email, at=now()))
        db.session.commit()
        flash("Email sent to " + g.user.notify_email, "success")
    except ApiError as error:
        flash(str(error), "danger")
    return redirect(url_for("today_page"))
