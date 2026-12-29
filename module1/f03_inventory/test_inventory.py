"""Tests of F03. Run them with:  python -m pytest module1/f03_inventory"""
from datetime import timedelta

from common.core import today
from common.models import Product
from common.testing import last, needs, order


@needs("f01_orders")
def test_product_with_history_is_archived_not_deleted(shop):
    order(shop)
    shop.post(f"/inventory/{shop.pid}", data=dict(act="delete"))
    assert last(Product, shop).active is False


@needs("f10_today")
def test_expiry_date_is_saved_and_warned_about(shop):
    soon = (today() + timedelta(days=10)).isoformat()
    shop.post("/inventory", data=dict(sku="S1", name="Serum", cost="100", price="200", stock="5", low="1", expires=soon))
    shop.post("/inventory", data=dict(sku="S2", name="Old Mask", cost="100", price="200", stock="5", low="1", expires="2020-01-01"))
    page = shop.get("/today").text
    assert "Expires soon" in page and "Expired" in page
