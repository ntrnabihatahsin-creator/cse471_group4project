"""F03 rules: every stock change, and the pieces that orders have reserved."""
from flask import g

from common.core import BadInput, db, now
from common.models import Order, OrderItem, StockMove


def reserved_stock():
    """{product id: pieces promised to confirmed or packed orders}, in one query for the whole shop."""
    return dict(db.session.query(OrderItem.product_id, db.func.sum(OrderItem.qty)).join(Order).filter(
        Order.user_id == g.user.id, Order.status.in_(["confirmed", "packed"])).group_by(OrderItem.product_id).all())


def move_stock(product, qty, reason, counted=None):
    """Every stock change goes through here, so the history is always complete."""
    if product.stock + qty < 0:
        raise BadInput(f"Not enough stock of {product.label}: {product.stock} on the shelf.")
    product.stock += qty
    db.session.add(StockMove(user_id=g.user.id, product_id=product.id, qty=qty, reason=reason,
                             counted=counted, at=now()))
