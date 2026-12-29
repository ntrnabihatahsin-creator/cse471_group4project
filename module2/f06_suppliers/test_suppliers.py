"""Tests of F06. Run them with:  python -m pytest module2/f06_suppliers"""
from app import db
from common.models import Product, Purchase, Supplier
from common.testing import last, needs


pytestmark = needs("f06_suppliers")


def test_purchase_updates_stock_cost_and_history(shop):
    shop.post("/purchases/save", data=dict(supplier="new", new_supplier="Mill", receipt_no="R-1", product=[shop.pid, "new"],
                                           line_name=["", "Blue Scarf"], qty=["10", "5"], cost=["400", "100"], paid="500", method="bKash"))
    purchase = last(Purchase, shop)
    assert (purchase.total, purchase.due) == (4500, 4000) and db.session.get(Product, shop.pid).stock == 10
    shop.post(f"/purchases/{purchase.id}/receive")
    shop.post(f"/purchases/{purchase.id}/receive")                   # a second click changes nothing
    db.session.expire_all()
    product = db.session.get(Product, shop.pid)
    assert (product.stock, product.cost) == (20, 350)
    shop.post(f"/purchases/{purchase.id}/pay", data=dict(amount="99999"))
    shop.post(f"/purchases/{purchase.id}/pay", data=dict(amount="1000", note="bill msg", method="Nagad"))
    assert last(Purchase, shop).due == 3000
    page = shop.get(f"/suppliers/{purchase.supplier_id}").text
    assert "bill msg" in page and "৳3,000.00" in page
    shop.post("/purchases/save", data=dict(supplier=purchase.supplier_id, receipt_no="R-1", product=shop.pid, line_name="", qty="1", cost="1"))
    assert Purchase.query.filter_by(user_id=shop.uid).count() == 1    # the same receipt twice


def test_refused_purchase_keeps_what_was_typed(shop):
    """An error must not empty the form, and must not save half of it."""
    typed = dict(supplier="new", new_supplier="Mill", receipt_no="R-77", receipt_text="Total 3500", paid="55", method="Nagad", due_on="2027-01-15",
                 product=[shop.pid, "new", ""], line_name=["", "Blue Scarf", "Mystery"], qty=["10", "5", "7"], cost=["400", "100", "90"])
    page = shop.post("/purchases/save", data=typed).text
    assert "Choose a product for every line" in page
    for value in ("Mill", "R-77", "Blue Scarf", "Mystery", "10", "5", "7", "400", "100", "90", "55", "Nagad", "2027-01-15"):
        assert f'value="{value}"' in page, value
    assert "Total 3500</textarea>" in page and '<option value="new" selected>New supplier' in page
    assert f'<option value="{shop.pid}" selected>' in page and page.count('<option value="new" selected>New product') == 1
    assert '<a class="nl on" aria-current="page" href="/purchases"' in page          # the menu item stays lit
    assert '<form method="post" action="/purchases" enctype' in page                # a receipt can still be read from here
    assert Purchase.query.filter_by(user_id=shop.uid).count() == 0
    assert Supplier.query.filter_by(user_id=shop.uid).count() == 0
    typed.update(product=[shop.pid, "new", "new"])                                  # corrected, and now it saves
    shop.post("/purchases/save", data=typed)
    assert last(Purchase, shop).total == 5130 and shop.get("/purchases/save").status_code == 302


def test_receipt_picture_mark_is_not_part_of_the_supplier():
    from common import extract
    assert extract.parse_receipt("Tangail Loom House (DEMO)\nRed Kurti 2 x 500 = 1000\nTotal 1000")["supplier"] == "Tangail Loom House"
