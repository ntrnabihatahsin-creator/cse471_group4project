"""F04 Fulfilment pipeline and stock sync. The rules are in set_status() in rules.py."""
from flask import flash, redirect, render_template, request, url_for

from common.core import app, db, f, mine, owner, q
from common.models import Order, STATUSES
from module2.f04_fulfilment.rules import NEXT, set_status


@app.route("/pipeline")
@owner
def pipeline():
    columns = {}
    for status in STATUSES:
        if status != "cancelled":
            rows = q(Order).filter_by(status=status).order_by(Order.id.desc())
            columns[status] = (rows.count(), rows.limit(15).all())
    return render_template("pipeline.html", columns=columns, NEXT=NEXT)


@app.route("/orders/<int:id>/status", methods=["POST"])
@owner
def order_status(id):
    order = mine(Order, id)
    set_status(order, f("status"), request.form)
    db.session.commit()
    flash(f"{order.code} is now {order.status}.", "success")
    return redirect(url_for("pipeline" if f("from") == "board" else "order_detail", **({} if f("from") == "board" else {"id": id})))
