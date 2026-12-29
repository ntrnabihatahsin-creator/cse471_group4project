"""Automatic work. GitHub Actions calls /tasks/daily once a day (see .github/workflows/daily.yml)."""
import hmac
import os

from flask import g, request

from common.apis import ApiError, write_sheet
from common.core import app, csrf, db, many, month_bounds, previous_month, today
from common.models import User
from module3.f10_today.pages import alert_email, monthly_email, send_once
from module3.f10_today.rules import action_items
from module3.f11_expenses.rules import roll_bills
from module3.f12_reports.pages import report_table


@app.route("/tasks/daily", methods=["POST"])
@csrf.exempt
def daily():
    secret = os.environ.get("TASK_KEY", "")
    if not secret or not hmac.compare_digest(secret, request.headers.get("X-Task-Key", "")):
        return {"error": "Wrong X-Task-Key"}, 403
    sent = {"alerts": 0, "monthly": 0, "sheets": 0, "failed": 0}
    start, end = month_bounds(previous_month(today().replace(day=1)))      # the month that just ended
    for user_id in [u.id for u in User.query.filter_by(role="owner", is_demo=False)]:
        g.user = db.session.get(User, user_id)
        try:
            run_for_shop(sent, start, end)
        except Exception:                                          # one shop's problem must not stop the others
            app.logger.exception("daily task failed for shop %s", user_id)
            db.session.rollback()
            sent["failed"] += 1
    return sent


def run_for_shop(sent, start, end):
    shop = g.user
    if shop.paused or not shop.notify_email:
        return
    roll_bills()
    items = action_items() if shop.notify_alerts else []
    if items:
        sent["alerts"] += send_once("alerts", f"{today()}", f"ReconcileX: {many(len(items), 'task')} for you", alert_email(items))
    if shop.notify_monthly and shop.created.date() < end:          # a shop opened this month has no old report
        new = send_once("monthly", f"{start:%Y-%m}", f"ReconcileX report for {start:%B %Y}", monthly_email(start, end))
        sent["monthly"] += new
        if new and shop.google_sheet_id:
            try:
                write_sheet(shop.google_sheet_id, f"ReconcileX {start:%Y-%m}", report_table(f"{start:%Y-%m}", start, end))
                sent["sheets"] += 1
            except ApiError:
                sent["failed"] += 1
