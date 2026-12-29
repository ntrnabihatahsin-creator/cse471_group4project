"""F01 Order capture and customer profiles: by hand, from a chat or its screenshot, or from Google Forms."""
from flask import flash, g, redirect, render_template, request, url_for

from common import extract
from common.apis import ApiError, read_form
from common.core import (app, audit, BadInput, day, db, f, many, mine, money, month_bounds, owner, q, search_words, to_money,
                         to_whole, whole)
from common.loader import use
from common.models import Audit, Customer, Order, OrderItem, Product, STATUSES
from module1.f01_orders.rules import change_promise, check_discount, find_customer, make_order, split_installments


@app.route("/orders")
@owner
def orders():
    status, search = request.args.get("status", ""), request.args.get("search", "").strip()[:60]
    rows = q(Order).join(Customer).order_by(Order.id.desc())
    if status in STATUSES:
        rows = rows.filter(Order.status == status)
    if search:
        like = f"%{search}%"
        rows = rows.filter(db.or_(Order.code.ilike(like), Customer.name.ilike(like), Customer.phone.like(like)))
    page = rows.paginate(per_page=25, error_out=False)
    return render_template("orders.html", page=page, status=status, search=search, STATUSES=STATUSES)


def active_products():
    return q(Product).filter_by(active=True).order_by(Product.name).all()


def read_phone(text):
    phone = extract.find_phone(extract.clean(text))
    if not phone:
        raise BadInput("Enter a mobile number such as 01712345678.")
    return phone


@app.route("/orders/new", methods=["GET", "POST"])
@owner
def order_new():
    products, draft = active_products(), None
    if request.method == "POST" and f("act") == "read":            # chat text or chat screenshot -> draft
        text, image = f("chat", limit=8000), request.files.get("image")
        if image and image.filename:
            text, problem = extract.read_image(image.read(), extract.score_chat, g.user.cloud_ocr)
            if problem:
                flash(problem, "warning")
        draft = extract.parse_chat(text, products)
        draft["text"] = text
        if draft["items"] or draft["phone"]:
            flash("Draft ready. Check every field, then save.", "info")
        else:
            flash("No order details were found. Fill in the form by hand.", "warning")
    elif request.method == "POST":
        try:
            order = add_order()
            flash(f"{order.code} saved.", "success")
            return redirect(url_for("order_detail", id=order.id))
        except BadInput as error:                                  # nothing is saved, and the form comes back filled in
            db.session.rollback()
            flash(str(error), "danger")
            products, draft = active_products(), typed_order()
    # phone numbers whose owners returned goods before, for the advance advice on the page
    risky = {c.phone: c.returns for c in q(Customer) if c.returns}
    return render_template("order_new.html", products=products, draft=draft, risky=risky, held=use("f03_inventory", "reserved_stock", dict)())


def read_lines():
    """The product lines of a form: [(product, quantity)]. Empty lines are skipped."""
    typed = list(zip(request.form.getlist("product"), request.form.getlist("qty")))
    if any(qty.strip() and not pid for pid, qty in typed):         # never leave a line out without saying so
        raise BadInput("Choose a product for every line, or clear its quantity.")
    return [(mine(Product, pid), to_whole(qty, low=1)) for pid, qty in typed if pid]


def add_order():
    lines = read_lines()
    customer = find_customer(f("name", limit=80), read_phone(f("phone")), f("address"))
    order = make_order(customer, lines, "chat" if f("source") == "chat" else "manual", f("terms", limit=120),
                       money("advance"), day("promised"), address=f("address"), delivery=money("delivery"), discount=money("discount"))
    parts = whole("parts", "Installments", blank=0)
    if parts:
        split_installments(order, parts, day("promised") or order.due_date)
    db.session.commit()
    return order


def typed_order():
    """What the owner typed, in the same shape as a chat that was read."""
    form = request.form
    names = ("name", "phone", "address", "delivery", "discount", "advance", "terms", "promised", "parts", "source")
    products, amounts = form.getlist("product"), form.getlist("qty")
    wanted = form.getlist("line_name") or [""] * len(products)     # names from a chat that are not in the inventory
    return {"items": [{"product_id": None if name and not pid else pid, "qty": qty, "name": name}
                      for pid, qty, name in zip(products, amounts, wanted) if pid or qty],
            **{name: form.get(name, "") for name in names}}


@app.route("/orders/<int:id>")
@owner
def order_detail(id):
    order = mine(Order, id)
    history = q(Audit).filter(db.or_(Audit.detail == order.code, Audit.detail.like(order.code + " %"))).order_by(Audit.id)
    profit_figures = use("f08_profit", "profit_figures", lambda start, end: {"rows": []})
    month = profit_figures(*month_bounds(f"{order.created:%Y-%m}"))       # the order's share of rent depends on its whole month
    return render_template("order_detail.html", o=order, history=history.all(), next=use("f04_fulfilment", "NEXT", {}).get(order.status, []),
                           profit=next((r for r in month["rows"] if r["order"].id == id), None),
                           providers=[p.strip() for p in (g.user.providers or "").split(",") if p.strip()],
                           couriers=[c.strip() for c in (g.user.couriers or "").split(",") if c.strip()],
                           products=active_products() if order.status == "new" else [])


@app.route("/orders/<int:id>/edit", methods=["POST"])
@owner
def order_edit(id):
    """Terms can change at any time. Products can change only before the order is confirmed."""
    order, act = mine(Order, id), f("act")
    if act == "terms":
        order.terms, order.packaging = f("terms", limit=120), money("packaging")
        change_promise(order, day("promised"))
        order.address = f("address") or order.address
        audit("order.edit", f"{order.code} terms, address or packaging saved")
    elif act == "items":
        if order.status != "new":
            raise BadInput("Products can be changed only while the order is new.")
        lines = read_lines()
        order.items.clear()
        for product, qty in lines:
            order.items.append(OrderItem(product_id=product.id, name=product.label, qty=qty,
                                         price=product.price, cost=product.cost))
        if not order.items:
            raise BadInput("Keep at least one product.")
        order.delivery, order.discount = money("delivery"), money("discount")
        check_discount(order)
        if (order.advance or 0) > order.total:
            raise BadInput("The promised advance is more than the new total. Keep the products, or cancel this order and make a new one.")
        order.installments.clear()
        audit("order.edit", f"{order.code} products changed")
    elif act == "installments":
        split_installments(order, whole("parts", "Installments"), day("first") or order.due_date)
    db.session.commit()
    flash("Changes saved.", "success")
    return redirect(url_for("order_detail", id=id))


@app.route("/customers", methods=["GET", "POST"])
@owner
def customers():
    if request.method == "POST":
        customer = mine(Customer, f("id"))
        phone = read_phone(f("phone"))
        if q(Customer).filter(Customer.phone == phone, Customer.id != customer.id).first():
            raise BadInput("Another customer already has that phone number.")
        customer.name, customer.phone, customer.address = f("name", limit=80) or "Unnamed", phone, f("address")
        audit("customer.edit", f"customer #{customer.id}")
        db.session.commit()
        flash("Customer updated.", "success")
        return redirect(url_for("customer_detail", id=customer.id))
    search, like = search_words()
    rows = q(Customer).order_by(Customer.name, Customer.id)
    if search:
        rows = rows.filter(db.or_(Customer.name.ilike(like, escape="\\"), Customer.phone.like(like, escape="\\"), Customer.address.ilike(like, escape="\\")))
    return render_template("customers.html", page=rows.paginate(per_page=50, error_out=False), search=search)


@app.route("/customers/<int:id>")
@owner
def customer_detail(id):
    return render_template("customer_detail.html", c=mine(Customer, id))


@app.route("/orders/import", methods=["GET", "POST"])
@owner
def order_import():
    """Google Forms: read the answers, show a preview, save only the ticked rows."""
    if not g.user.google_form_id:
        flash("Add your Google Form ID in Settings first.", "warning")
        return redirect(url_for("settings_page", _anchor="google"))
    try:
        answers = read_form(g.user.google_form_id)
    except ApiError as error:
        flash(str(error), "danger")
        return redirect(url_for("orders"))
    products = active_products()
    done = {o.source_ref for o in q(Order).filter_by(source="form")}
    rows = [check_answer(a, products, done) for a in answers]
    if request.method == "POST":
        chosen, saved = set(request.form.getlist("row")), 0
        for row in rows:
            if row["id"] in chosen and not row["problem"]:
                customer = find_customer(row["name"][:80], row["phone"], row["address"][:200])
                make_order(customer, row["lines"], "form", "Google Form", row["advance"], source_ref=row["id"],
                           address=row["address"][:200])
                saved += 1
        db.session.commit()
        flash(f"{many(saved, 'order')} imported.", "success")
        return redirect(url_for("orders"))
    return render_template("order_import.html", rows=rows)


def check_answer(answer, products, done):
    """Turn one form answer into order lines, or say what is wrong with it."""
    row = dict(answer, phone=extract.find_phone(extract.clean(answer["phone"])), lines=[], advance=0, problem="")
    names = [n.strip() for n in answer["product"].split(",") if n.strip()]
    counts = [n.strip() for n in extract.clean(answer["qty"]).split(",") if n.strip()]
    if answer["id"] in done:
        row["problem"] = "Already imported"
    elif not row["phone"]:
        row["problem"] = "No valid phone number"
    elif not names:
        row["problem"] = "No product"
    else:
        try:
            row["advance"] = to_money(extract.clean(answer["advance"]), "Advance")
            for i, name in enumerate(names):
                product = extract.find_product(name, products)
                if not product:
                    raise BadInput(f"{name} is not in your inventory")
                row["lines"].append((product, to_whole(counts[i] if i < len(counts) else "1", low=1)))
        except BadInput as error:
            row["problem"] = str(error)
    return row
