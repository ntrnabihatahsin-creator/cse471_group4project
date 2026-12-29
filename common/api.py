"""ReconcileX's own JSON API, for Postman and other programs.

Send the header  X-API-Key: <the shop's key>  with every request. The website never shows the key:
the description of ReconcileX.postman_collection.json has the command that copies it.
"""
from functools import wraps

from flask import g, request

from common import extract
from common.core import app, BadInput, csrf, db, month_bounds, now, q, to_money, to_whole
from common.models import Order, Product, User
from module1.f01_orders.rules import find_customer, make_order
from module1.f02_payments.rules import add_payment
from module3.f10_today.rules import action_items
from module3.f12_reports.rules import report_figures


def api(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        key = request.headers.get("X-API-Key", "")
        g.user = User.query.filter_by(api_key=key, role="owner").first() if key else None
        if not g.user:
            return {"error": "Missing or wrong X-API-Key"}, 401
        if g.user.paused:
            return {"error": "This shop is paused"}, 403
        return view(*args, **kwargs)
    return csrf.exempt(wrapper)


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise BadInput("Send a JSON object.")
    return data


def show(order):
    return {"code": order.code, "status": order.status, "customer": order.customer.name, "total": order.total,
            "delivery": order.delivery, "discount": order.discount, "address": order.address,
            "received": order.received, "with_courier": order.held, "due": order.due,
            "items": [{"sku": i.product.sku, "name": i.name, "qty": i.qty, "price": i.price} for i in order.items]}


@app.route("/api/products")
@api
def api_products():
    return {"products": [{"sku": p.sku, "name": p.label, "price": p.price, "stock": p.stock, "available": p.available}
                         for p in q(Product).filter_by(active=True)]}


@app.route("/api/orders", methods=["GET", "POST"])
@api
def api_orders():
    if request.method == "GET":
        return {"orders": [show(o) for o in q(Order).order_by(Order.id.desc()).limit(50)]}
    data, lines = body(), []
    phone = extract.find_phone(str(data.get("phone", "")))
    if not phone:
        raise BadInput("phone must be a mobile number such as 01712345678.")
    for item in data.get("items") or []:
        product = q(Product).filter_by(sku=str(item.get("sku", "")), active=True).first() if isinstance(item, dict) else None
        if not product:
            raise BadInput("Every item needs a known sku.")
        lines.append((product, to_whole(item.get("qty", 1), low=1)))
    address = str(data.get("address") or "")[:200]
    customer = find_customer(str(data.get("name") or "")[:80], phone, address)
    order = make_order(customer, lines, "api", advance=to_money(data.get("advance"), "Advance"),
                       address=address, delivery=to_money(data.get("delivery"), "Delivery"),
                       discount=to_money(data.get("discount"), "Discount"))
    db.session.commit()
    return show(order), 201


@app.route("/api/orders/<code>")
@api
def api_order(code):
    return show(q(Order).filter_by(code=code.upper()).first_or_404())


@app.route("/api/payments/read", methods=["POST"])
@api
def api_payment_read():
    """Text in, fields out. Nothing is saved."""
    fields = extract.parse_payment(str(body().get("text", ""))[:20000])
    return dict(fields, paid_at=fields["paid_at"].isoformat() if fields["paid_at"] else None)


@app.route("/api/payments", methods=["POST"])
@api
def api_payments():
    data = body()
    fields = extract.parse_payment(str(data.get("text", ""))[:20000])
    payment, message, _ = add_payment(dict(fields, paid_at=fields["paid_at"] or now()),
                                      "merchant" if data.get("source") == "merchant" else "buyer")
    db.session.commit()
    return {"message": message, "txn_id": payment.txn_id, "amount": payment.amount, "verified": payment.verified,
            "order": payment.order.code if payment.order else None}, 201


@app.route("/api/today")
@api
def api_today():
    return {"items": [{"priority": i["priority"], "kind": i["kind"], "text": i["text"], "amount": i["amount"]} for i in action_items()]}


@app.route("/api/report")
@api
def api_report():
    figures = report_figures(*month_bounds(request.args.get("month")))
    return {k: figures[k] for k in ("sales", "cash", "expenses", "suppliers", "refunds", "profit", "outstanding")}
