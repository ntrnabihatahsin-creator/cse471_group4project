"""F12 Reports and insights: a month or a year, every total opens its records, export to Google Sheets or CSV."""
import csv
import io

from flask import Response, flash, g, redirect, render_template, request, url_for

from common.apis import ApiError, write_sheet
from common.core import app, audit, db, month_bounds, month_name, owner, previous_month, q, today
from common.models import Payment, Product, Purchase
from module3.f11_expenses.rules import vat_figures
from module3.f12_reports.rules import insights, report_figures, trend


LEFT = {"ads": "Advertising without a sale to share it", "other": "Running costs without a sale to share them"}


def period():
    """(name, start, end, the period before) from ?month=2026-12 or ?month=2026"""
    start, end = month_bounds(request.values.get("month"))
    if (end - start).days > 40:
        return f"{start:%Y}", start, end, f"{start.year - 1}"
    return f"{start:%Y-%m}", start, end, previous_month(start)


@app.route("/reports")
@owner
def reports():
    name, start, end, before = period()
    figures, old = report_figures(start, end), report_figures(*month_bounds(before))
    checklist = [("VAT rate set in Settings", bool(g.user.vat_rate)),
                 ("Expenses recorded in this period", figures["expenses"] > 0),
                 ("Every payment linked to an order, all time", not q(Payment).filter_by(order_id=None, direction="in", status="confirmed").first()),
                 ("Every purchase has a receipt number, all time", not q(Purchase).filter_by(receipt_no="").first())]
    return render_template("reports.html", name=name, before=before, now=figures, old=old, vat=vat_figures(start, end),
                           inventory=sum(p.stock * p.cost for p in q(Product)), checklist=checklist, trend=trend(),
                           tips=insights(figures, old, month_name(before)), year=len(name) == 4, this_month=f"{today():%Y-%m}")


@app.route("/reports/records")
@owner
def report_records():
    """The exact records behind one total."""
    name, start, end, _ = period()
    figures, figure = report_figures(start, end), request.args.get("figure", "sales")
    kinds = {"cash": ("Customer payment", "Courier settlement"), "expenses": ("Expense",),
             "suppliers": ("Supplier payment",), "refunds": ("Refund",)}
    if figure in kinds:
        rows = [dict(day=m["day"], text=f"{m['kind']} · {m['text']}", amount=abs(m["amount"]), order=m["order"])
                for m in figures["moves"] if m["kind"] in kinds[figure]]
    else:
        value = {"profit": lambda r: r["profit"], "outstanding": lambda r: r["order"].due}.get(figure, lambda r: r["sales"])
        rows = [dict(day=r["order"].created.date(), text=r["order"].status, amount=value(r), order=r["order"])
                for r in figures["rows"] if value(r)]
        figure = figure if figure in ("profit", "outstanding") else "sales"
        if figure == "profit":                                     # costs that no order could carry
            rows += [dict(day=None, text=LEFT[name], amount=-cost, order=None) for name, cost in figures["left"].items() if cost]
    return render_template("report_records.html", name=name, figure=figure, rows=rows, total=sum(r["amount"] for r in rows))


def report_table(name, start, end):
    """The rows that go to Google Sheets and CSV. Customer names are left out."""
    figures, vat = report_figures(start, end), vat_figures(start, end)
    rows = [["ReconcileX report", name], ["Shop", g.user.shop], []]
    rows += [[label, figures[k]] for label, k in (("Sales", "sales"), ("Cash received", "cash"), ("Expenses paid", "expenses"),
             ("Paid to suppliers", "suppliers"), ("Refunds paid", "refunds"), ("Estimated profit", "profit"), ("Outstanding", "outstanding"))]
    rows += [["VAT charged", vat["charged"]], ["VAT of this period (guidance)", vat["payable"]], ["Profit after VAT", figures["after_vat"]], []]
    rows.append(["Order", "Date", "Status", "Sales", "Received", "With courier", "Due", "Product cost", "Courier", "Packaging", "Wallet fee", "Advertising", "Running costs", "Estimated profit"])
    for r in figures["rows"]:
        o = r["order"]
        rows.append([o.code, f"{o.created:%Y-%m-%d}", o.status, r["sales"], o.received, o.held, o.due, r["cost"], r["courier"],
                     r["packaging"], r["wallet"], r["ads"], r["other"], r["profit"]])
    rows += [[LEFT[name]] + [""] * 12 + [-cost] for name, cost in figures["left"].items() if cost]
    return rows


@app.route("/reports/export")
@owner
def export_csv():
    name, start, end, _ = period()
    out = io.StringIO()
    out.write("\ufeff")                                            # lets Excel show Bangla correctly
    for row in report_table(name, start, end):                     # a leading ' stops Excel from running text as a formula
        csv.writer(out).writerow(["'" + c if isinstance(c, str) and c[:1] in "=+-@" and c else c for c in row])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=reconcilex-{name}.csv"})


@app.route("/reports/sheet", methods=["POST"])
@owner
def export_sheet():
    name, start, end, _ = period()
    if not g.user.google_sheet_id:
        flash("Add your Google Sheet ID in Settings first.", "warning")
        return redirect(url_for("settings_page", _anchor="google"))
    try:
        link = write_sheet(g.user.google_sheet_id, f"ReconcileX {name}", report_table(name, start, end))
        audit("report.sheet", name)
        db.session.commit()
        flash(f"Report for {month_name(name)} was written to your Google Sheet: {link}", "success")
    except ApiError as error:
        flash(str(error), "danger")
    return redirect(url_for("reports", month=name))
