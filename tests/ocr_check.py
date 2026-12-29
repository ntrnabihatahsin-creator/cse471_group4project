"""Measures how well images are read:   python tests/ocr_check.py samples

Compares every image with expected.json. 'Same ID' treats 0/O and 1/I/L as equal, as the website does.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
from common import extract  # noqa: E402

NAMES = ["Red Kurti M", "Blue Kurti L", "Jamdani Saree", "Cotton Scarf", "Jute Tote Bag", "White Panjabi 42", "Brass Earrings", "Nakshi Kantha Quilt"]
PRODUCTS = [SimpleNamespace(id=i, sku=f"P{i:03d}", name=n, variant="", label=n) for i, n in enumerate(NAMES)]
FOLDER = sys.argv[1] if len(sys.argv) > 1 else "samples"


def same(txn_id):
    return txn_id.replace("O", "0").replace("I", "1").replace("L", "1")


def check(row):
    file, want = row
    started = time.time()
    with open(os.path.join(FOLDER, file), "rb") as image:
        data = image.read()
    if want["kind"] == "payment":
        text, _ = extract.read_image(data, extract.score_payment)
        got = extract.parse_payment(text)
        result = {"exact ID": got["txn_id"] == want["txn_id"], "same ID": same(got["txn_id"]) == same(want["txn_id"]),
                  "amount": abs(got["amount"] - want["amount"]) < .01, "wallet": got["provider"] == want["provider"],
                  "date and time": bool(got["paid_at"]) and f"{got['paid_at']:%Y-%m-%d %H:%M}" == want["date"]}
    elif want["kind"] == "receipt":
        text, _ = extract.read_image(data, extract.score_receipt)
        got = extract.parse_receipt(text, PRODUCTS)
        lines = [[NAMES[i["product_id"]] if i["product_id"] is not None else i["name"], i["qty"], i["cost"]] for i in got["items"]]
        result = {"all lines": lines == want["items"], "receipt number": got["receipt_no"] == want["receipt_no"], "supplier": got["supplier"] == want["supplier"]}
    else:
        text, _ = extract.read_image(data, extract.score_chat)
        got = extract.parse_chat(text, PRODUCTS)
        result = {"phone": got["phone"] == want["phone"], "name": got["name"] == want["name"], "advance": got["advance"] == want["advance"],
                  "products": [[i["name"], i["qty"]] for i in got["items"]] == want["items"]}
    return file, want, got, text, result, time.time() - started


if __name__ == "__main__":
    with open(os.path.join(FOLDER, "expected.json"), encoding="utf-8") as file:
        rows = json.load(file)
    totals, seconds = {}, []
    with ThreadPoolExecutor(4) as pool:
        for file, want, got, text, result, took in pool.map(check, rows.items()):
            seconds.append(took)
            for name, ok in result.items():
                good, count = totals.get((want["kind"], name), (0, 0))
                totals[want["kind"], name] = (good + ok, count + 1)
            wrong = [name for name, ok in result.items() if not ok]
            if wrong:
                print(f"{file}: {', '.join(wrong)}")
                if "-v" in sys.argv:
                    print("   want", want, "\n   got ", got, "\n", text)
    for (kind, name), (good, count) in totals.items():
        print(f"{kind:8} {name:15} {good}/{count}  {good / count:.0%}")
    print(f"average {sum(seconds) / len(seconds):.1f} s for one image")
