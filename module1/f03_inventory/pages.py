"""F03 Product and inventory register, with a quick stock count."""
from flask import flash, g, redirect, render_template, request, url_for

from common.core import app, audit, BadInput, day, db, f, mine, money, owner, q, search_words, whole
from common.models import OrderItem, Product, PurchaseItem, StockMove
from module1.f03_inventory.rules import move_stock, reserved_stock


@app.route("/inventory", methods=["GET", "POST"])
@owner
def inventory():
    if request.method == "POST":
        product = Product(user_id=g.user.id, stock=0, active=True)
        fill(product)
        db.session.add(product)
        db.session.flush()
        opening = whole("stock", "Opening stock", blank=0)
        if opening:
            move_stock(product, opening, "opening stock")
        audit("product.add", product.sku)
        db.session.commit()
        flash("Product added.", "success")
        return redirect(url_for("inventory"))
    search, like = search_words()
    rows = q(Product).filter_by(active=True).order_by(Product.name)
    if search:
        rows = rows.filter(db.or_(Product.name.ilike(like, escape="\\"), Product.sku.ilike(like, escape="\\"), Product.variant.ilike(like, escape="\\")))
    rows = rows.all()
    moves = q(StockMove).order_by(StockMove.id.desc()).limit(20).all()
    counts = q(StockMove).filter(StockMove.counted.isnot(None)).order_by(StockMove.id.desc()).limit(20).all()
    return render_template("inventory.html", rows=rows, search=search, held=reserved_stock(), moves=moves, counts=counts,
                           archived=q(Product).filter_by(active=False).all())


def fill(product):
    """Copy the form into a product. Used for adding and for editing."""
    sku, name = f("sku", limit=40), f("name", limit=80)
    if not sku or not name:
        raise BadInput("A product needs a SKU and a name.")
    if q(Product).filter(db.func.lower(Product.sku) == sku.lower(), Product.id != (product.id or 0)).first():
        raise BadInput("That SKU already exists.")
    product.sku, product.name, product.variant = sku, name, f("variant", limit=40)
    product.cost, product.price = money("cost"), money("price")
    product.low = whole("low", "Low-stock level", blank=3)
    product.expires = day("expires")


@app.route("/inventory/<int:id>", methods=["GET", "POST"])
@owner
def product_edit(id):
    product = mine(Product, id)
    if request.method == "POST":
        act = f("act")
        if act == "edit":
            old = product.price
            fill(product)
            audit("product.edit", f"{product.sku} price {old} -> {product.price}")
            flash("Product updated. Old orders keep their old price.", "success")
        elif act == "count":
            counted = whole("counted", "Counted stock")
            difference = counted - product.stock
            move_stock(product, difference, "stock count", counted=counted)
            audit("stock.count", f"{product.sku} counted {counted}, difference {difference:+d}")
            flash(f"Difference of {difference:+d} recorded." if difference else "The count matches the system.",
                  "warning" if difference else "success")
        elif act == "delete":
            used = OrderItem.query.filter_by(product_id=id).first() or PurchaseItem.query.filter_by(product_id=id).first()
            if used:                                              # history must stay readable
                if product.reserved:
                    raise BadInput("This product is reserved for an open order.")
                product.active = False
                flash("Product archived, because past orders or purchases use it.", "success")
            else:
                StockMove.query.filter_by(product_id=id).delete()
                db.session.delete(product)
                flash("Product deleted.", "success")
            audit("product.remove", product.sku)
        elif act == "restore":
            product.active = True
            flash("Product restored.", "success")
        db.session.commit()
        return redirect(url_for("inventory"))
    return render_template("product_edit.html", p=product,
                           moves=q(StockMove).filter_by(product_id=id).order_by(StockMove.id.desc()).limit(50).all())
