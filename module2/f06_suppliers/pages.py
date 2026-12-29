"""F06 Supplier purchases and stock receipt, with a dated history of what was paid to each supplier."""
from flask import flash, g, redirect, render_template, request, url_for

from common import extract
from common.core import app, audit, BadInput, day, db, f, mine, money, now, owner, q, tk, to_money, to_whole, today
from common.models import Product, Purchase, PurchaseItem, Supplier, SupplierPayment
from module1.f03_inventory.rules import move_stock


@app.route("/suppliers", methods=["GET", "POST"])
@owner
def suppliers():
    if request.method == "POST":
        name = f("name", limit=80)
        if not name:
            raise BadInput("Enter the supplier's name.")
        supplier = mine(Supplier, f("id")) if f("id") else Supplier(user_id=g.user.id)
        supplier.name, supplier.phone = name, f("phone", limit=20)
        db.session.add(supplier)
        audit("supplier.save", name)
        db.session.commit()
        flash("Supplier saved.", "success")
        return redirect(url_for("supplier_detail", id=supplier.id))
    return render_template("suppliers.html", rows=q(Supplier).order_by(Supplier.name).all())


@app.route("/suppliers/<int:id>")
@owner
def supplier_detail(id):
    supplier = mine(Supplier, id)
    paid = sorted((p for pu in supplier.purchases for p in pu.payments), key=lambda p: (p.paid_on, p.id), reverse=True)
    return render_template("supplier_detail.html", s=supplier, paid=paid)


@app.route("/suppliers/<int:id>/delete", methods=["POST"])
@owner
def supplier_delete(id):
    supplier = mine(Supplier, id)
    if supplier.purchases:
        raise BadInput("This supplier has purchases, so the record must stay.")
    db.session.delete(supplier)
    audit("supplier.delete", supplier.name)
    db.session.commit()
    flash("Supplier deleted.", "success")
    return redirect(url_for("suppliers"))


@app.route("/purchases", methods=["GET", "POST"])
@owner
def purchases():
    draft = None
    if request.method == "POST":                                   # receipt photo or text -> draft lines
        text, image = f("text", limit=8000), request.files.get("image")
        if image and image.filename:
            text, problem = extract.read_image(image.read(), extract.score_receipt, g.user.cloud_ocr)
            if problem:
                flash(problem, "warning")
        draft = extract.parse_receipt(text, q(Product).filter_by(active=True).all())
        draft["supplier_id"] = next((s.id for s in q(Supplier) if extract.same_word(s.name) == extract.same_word(draft["supplier"])), None)
        if not draft["items"]:
            flash("No product lines were found. Enter them by hand.", "warning")
        elif draft["checked"]:
            flash("Receipt read, and the lines add up to the printed total. Check it, then save.", "success")
        else:
            flash("Receipt read, but the lines do not match a printed total. Check every number.", "warning")
        if not draft["items"] and not draft["text"]:
            draft = None                                           # nothing was read, so there is nothing to keep
    return show_page(draft)


def show_page(draft=None):
    return render_template("purchases.html", draft=draft, suppliers=q(Supplier).order_by(Supplier.name).all(),
                           products=q(Product).filter_by(active=True).order_by(Product.name).all(),
                           page=q(Purchase).order_by(Purchase.id.desc()).paginate(per_page=25, error_out=False))


@app.route("/purchases/save", methods=["GET", "POST"])
@owner
def purchase_save():
    if request.method == "GET":
        return redirect(url_for("purchases"))
    try:
        purchase = add_purchase()
    except BadInput as error:                                      # nothing is saved, and the form comes back filled in
        db.session.rollback()
        flash(str(error), "danger")
        return show_page(typed_draft())
    flash("Draft saved. Confirm the receipt when the goods arrive.", "success")
    return redirect(url_for("purchase_detail", id=purchase.id))


def typed_draft():
    """What the owner typed, in the same shape as a receipt that was read."""
    form = request.form
    lines = zip(form.getlist("product"), form.getlist("line_name"), form.getlist("qty"), form.getlist("cost"))
    new = form.get("supplier") == "new"
    return {"items": [{"name": name, "qty": qty, "cost": cost, "product_id": None if choice == "new" else choice}
                      for choice, name, qty, cost in lines if choice or name or qty or cost],
            "supplier_id": None if new else form.get("supplier"), "supplier": (form.get("new_supplier") or "Unnamed supplier") if new else "",
            "text": form.get("receipt_text", ""), **{name: form.get(name, "") for name in ("receipt_no", "paid", "method", "due_on")}}


def add_purchase():
    if f("supplier") == "new":
        supplier = Supplier(user_id=g.user.id, name=f("new_supplier", limit=80) or "Unnamed supplier")
        db.session.add(supplier)
    else:
        supplier = mine(Supplier, f("supplier") or 0) if f("supplier") else None
    if not supplier:
        raise BadInput("Choose a supplier.")
    purchase = Purchase(user_id=g.user.id, supplier=supplier, due_on=day("due_on"), receipt_no=f("receipt_no", limit=40),
                        receipt_text=f("receipt_text", limit=8000), created=now())
    db.session.add(purchase)
    if purchase.receipt_no and any(extract.same_word(p.receipt_no) == extract.same_word(purchase.receipt_no)
                                   for p in supplier.purchases if p is not purchase):
        raise BadInput(f"Receipt {purchase.receipt_no} from this supplier is already saved.")
    form = request.form
    for choice, name, qty, cost in zip(form.getlist("product"), form.getlist("line_name"), form.getlist("qty"), form.getlist("cost")):
        if not choice:
            if qty.strip() or cost.strip():
                raise BadInput("Choose a product for every line, or clear the line.")
            continue
        qty, cost = to_whole(qty, low=1), to_money(cost, "Unit cost", low=0.01, blank=None)
        product = new_product(name, cost) if choice == "new" else mine(Product, choice)
        purchase.items.append(PurchaseItem(product_id=product.id, qty=qty, cost=cost))
    if not purchase.items:
        raise BadInput("Add at least one product line.")
    db.session.flush()
    paid = money("paid")
    if paid:
        pay(purchase, paid)
    audit("purchase.draft", f"#{purchase.id} {supplier.name} {tk(purchase.total)}")
    db.session.commit()
    return purchase


def new_product(name, cost):
    """A receipt line for something not sold before: price it from the target margin."""
    name = name.strip()[:80]
    if not name:
        raise BadInput("Name the new product.")
    share = min((g.user.target_margin or 0) + (g.user.wallet_fee_pct or 0), 90) / 100
    number = q(Product).count() + 1
    while q(Product).filter_by(sku=f"P{number:03d}").first():
        number += 1
    product = Product(user_id=g.user.id, sku=f"P{number:03d}", name=name, cost=cost, price=round(cost / (1 - share)), stock=0, active=True)
    db.session.add(product)
    db.session.flush()
    audit("product.add", f"{product.sku} from a receipt")
    return product


@app.route("/purchases/<int:id>")
@owner
def purchase_detail(id):
    return render_template("purchase_detail.html", p=mine(Purchase, id))


@app.route("/purchases/<int:id>/<act>", methods=["POST"])
@owner
def purchase_act(id, act):
    purchase = mine(Purchase, id)
    if act == "receive":
        if purchase.status != "draft":
            raise BadInput("These goods were already received.")
        for item in purchase.items:
            value = max(item.product.stock, 0) * item.product.cost + item.qty * item.cost
            move_stock(item.product, item.qty, f"purchase #{purchase.id}")
            item.product.cost = round(value / item.product.stock, 2)      # average cost of old and new stock
        purchase.status = "received"
        audit("purchase.receive", f"#{purchase.id}")
        flash("Stock updated.", "success")
    elif act == "pay":
        pay(purchase, money("amount", low=0.01, blank=None))
        flash("Payment recorded.", "success")
    elif act == "delete":
        if purchase.status != "draft" or purchase.payments:
            raise BadInput("Only an unpaid draft can be deleted.")
        db.session.delete(purchase)
        audit("purchase.delete", f"#{id}")
        db.session.commit()
        flash("Draft deleted.", "success")
        return redirect(url_for("purchases"))
    db.session.commit()
    return redirect(url_for("purchase_detail", id=id))


def pay(purchase, amount):
    if amount > purchase.due + 0.009:
        raise BadInput(f"Only {tk(purchase.due)} is due on this purchase.")
    db.session.add(SupplierPayment(user_id=g.user.id, purchase=purchase, amount=amount, method=f("method", limit=20) or "Cash",
                                   txn_id=f("txn_id", limit=30), note=f("note", limit=300), paid_on=day("paid_on") or today()))
    audit("supplier.pay", f"#{purchase.id} {tk(amount)}")
