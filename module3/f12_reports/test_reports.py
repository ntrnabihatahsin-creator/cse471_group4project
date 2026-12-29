"""Tests of F12. Run them with:  python -m pytest module3/f12_reports"""
from common import apis
from common.testing import needs, order, pay, Reply, spend


pytestmark = needs("f12_reports")


@needs("f01_orders", "f02_payments")
def test_vat_profit_and_report_agree(shop):
    shop.post("/settings", data=dict(shop="Test", auto_match="on", vat_rate="25", wallet_fee_pct="2", target_margin="30"))
    o = order(shop)
    pay(shop, "VAT1234567", 1000)
    shop.post("/expenses", data=dict(kind="paid", category="advertising", amount="100"))
    report = shop.get("/reports").text
    assert "৳200.00" in report                                       # VAT inside 1000 at 25%
    assert "৳280.00" in shop.get("/profit").text                      # 1000 - 600 - 20 wallet - 100 ads
    assert "৳280.00" in shop.get("/reports/records?figure=profit").text
    csv = shop.get("/reports/export").text
    assert o.code in csv and "Ayesha" not in csv


def test_google_sheet_export(shop, monkeypatch):
    calls = []
    monkeypatch.setattr(apis, "google_headers", lambda scope: {})
    monkeypatch.setattr(apis.requests, "request", lambda m, url, **k: calls.append((m, url, k)) or Reply({"sheets": []}))
    shop.post("/settings", data=dict(shop="Test", google_sheet_id="1AbCdEfGhIjKlMnOpQrStUvWx"))
    assert "written to your Google Sheet" in shop.post("/reports/sheet", data=dict(month="2026"), follow_redirects=True).text
    assert calls[-1][0] == "PUT" and calls[-1][2]["json"]["values"][0] == ["ReconcileX report", "2026"]


@needs("f01_orders", "f10_today")
def test_profit_after_vat_is_the_same_everywhere(shop):
    shop.post("/settings", data=dict(shop="Test", vat_rate="25"))
    order(shop)                                                          # 1000 - 600 = 400, with 200 VAT inside
    spend(shop, "Internet", "115", vat_input="15")                       # 285 before VAT, 185 VAT to pay
    for page in ("/profit", "/dashboard", "/reports", ):
        assert "৳100.00" in shop.get(page).text, page
    assert "Profit after VAT,100.0" in shop.get("/reports/export").text
