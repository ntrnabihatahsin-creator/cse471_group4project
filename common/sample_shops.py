"""Five made-up shops. Each one is a normal account: sign in with the email in its shop.json and PASSWORD, below.

On a laptop, first_sign_in() makes a shop the first time its owner signs in.
`flask demo clothing` takes that shop back to its first day. A shop can also have a database file of its own:

    python -m common.sample_shops clothing         makes instance/shop_clothing.db the first time, then opens it on port 5001
    python -m common.sample_shops clothing build   only makes the file

To put all of them in one database, for the website online, run  flask shops  (see docs/ONLINE.md).

The shops are described in samples/<kind>/shop.json. Records are made through the same rules as real work
(make_order, add_payment, set_status ...), so a sample can never show a total that the website would not calculate.
"""
import json
import os
import random
import secrets
import socket
import subprocess
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # the project folder
KINDS = ("clothing", "stationery", "beauty", "food", "gadgets")     # the last two have records, but no message files
MAKING = threading.Lock()                  # one shop is made at a time, so two quick clicks cannot make it twice
PASSWORD = "DemoOnly-2026"                 # of all five owners on a laptop. Online they get another one, see docs/ONLINE.md
SAMPLE_DAY = datetime(2026, 12, 26, 10)         # "today" in the samples. It is fixed, so the pictures always match the records
START = SAMPLE_DAY


def load(kind):
    return json.loads((HERE / "samples" / kind / "shop.json").read_text(encoding="utf-8"))


def fill(kind, password=PASSWORD, start=None):
    """Make the owner and all records of one shop. It refuses to run twice.
    The records end on `start`: a fixed day for the samples, today for the website online."""
    from flask import g
    from werkzeug.security import generate_password_hash
    from common.core import db
    from common.models import User
    email = load(kind)["email"]
    if User.query.filter_by(email=email).first():
        raise SystemExit("This sample shop is already in the database.")
    user = User(email=email, pw=generate_password_hash(password), role="owner", api_key=secrets.token_hex(24))
    try:
        db.session.add(user)
        db.session.flush()
        build(kind, user, start)
        db.session.commit()
    finally:
        g.pop("clock", None)
    return user


def build(kind, user, start=None):
    """The settings and records of one shop. demo.reset_demo() uses this too."""
    global START
    from flask import g
    from common import demo
    from common.models import User
    data = load(kind)
    g.user, demo.START = user, start or SAMPLE_DAY
    START = demo.START
    for name in ("vat_day", "wallet_fee_pct", "profit_goal", "auto_match", "providers", "couriers", "google_form_id", "google_sheet_id"):
        setattr(user, name, User.__table__.c[name].default.arg)   # a reset also undoes changed settings
    user.notify_email, user.notify_alerts, user.notify_monthly = "", False, False
    user.cloud_ocr = False                                        # images stay on this laptop, until the owner changes it in Settings
    for name, value in data["settings"].items():
        setattr(user, name, value)
    user.created = demo.at(185)
    shop = Shop(data)
    shop.past_orders()
    shop.last_days()


def kind_of(email):
    """'clothing', 'stationery' and so on for the owner of one of these shops, or None for everybody else."""
    files = ((kind, HERE / "samples" / kind / "shop.json") for kind in KINDS)
    return next((kind for kind, file in files if file.exists() and load(kind)["email"] == email), None)


def first_sign_in(email, password):
    """On a laptop, make one of these shops when its owner signs in for the first time. It takes about 10 seconds.
    Online nothing is made here, and also not in a database file that holds one shop."""
    from common.core import ONLINE
    from common.models import User
    if ONLINE or os.environ.get("ONE_SHOP") or password != PASSWORD:
        return None
    kind = kind_of(email)
    if not kind:
        return None
    with MAKING:
        return User.query.filter_by(email=email).first() or fill(kind)


def wallet_text(provider, amount, sender, txn_id, when):
    """The message a shop owner gets when money arrives."""
    if provider == "Nagad":
        return f"Money Received.\nAmount: Tk {amount:,.2f}\nSender: {sender}\nRef: N/A\nTxnID: {txn_id}\nBalance: Tk 8,410.20\n{when:%d/%m/%Y %H:%M}"
    if provider == "Rocket":
        return f"Tk{amount:,.2f} received from A/C:{sender} Fee:Tk0.00, Your A/C Balance: Tk8,410.20 TxnId:{txn_id} Date:{when:%d-%b-%y %I:%M:%S %p}"
    return f"You have received Tk {amount:,.2f} from {sender}. Fee Tk 0.00. Balance Tk 8,410.20. TrxID {txn_id} at {when:%d/%m/%Y %H:%M}"


def buyer_text(provider, amount, shop_phone, txn_id, when):
    """The words on the customer's own success screen. It shows the shop's number, not the customer's."""
    return f"{provider}\nSend Money\nSuccessful\nTk {amount:,.2f}\nTo {shop_phone}\nTime {when:%I:%M %p, %d %b %Y}\nTransaction ID {txn_id}"


class Shop:
    def __init__(self, data):
        from flask import g
        from common import demo
        from common.core import db
        from common.models import Product, Supplier
        from module1.f01_orders.rules import find_customer
        from module1.f03_inventory.rules import move_stock
        self.data, self.demo, self.db, self.rng = data, demo, db, random.Random(data["seed"])
        self.suppliers = [Supplier(user_id=g.user.id, name=name, phone=phone) for name, phone in data["suppliers"]]
        db.session.add_all(self.suppliers)
        self.products, self.level, self.source = {}, {}, {}
        for sku, name, variant, cost, price, level, low, supplier, *expires in data["products"]:
            product = Product(user_id=g.user.id, sku=sku, name=name, variant=variant, cost=cost, price=price, low=low, stock=0, active=True,
                              expires=START.date() + timedelta(days=expires[0]) if expires else None)
            db.session.add(product)
            db.session.flush()
            move_stock(product, level, "opening stock")
            self.products[sku], self.level[sku], self.source[sku] = product, level, supplier
        self.customers = [find_customer(name, phone, address) for name, phone, address in data["customers"]]
        db.session.flush()

    def pay(self, order, amount, provider, txn_id=None, source="merchant", sender=None):
        """One payment message, saved the same way as on the Payments page."""
        from common import extract
        from common.core import now
        from module1.f02_payments.rules import add_payment, link_payment
        letters = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
        txn_id = txn_id or ("".join(self.rng.choice("0123456789") for _ in range(10)) if provider == "Rocket" else
                            "".join(self.rng.choice(letters) for _ in range(7 if provider == "Nagad" else 9)) + self.rng.choice("23456789"))
        sender = sender or order.customer.phone
        text = (wallet_text(provider, amount, sender, txn_id, now()) if source == "merchant"
                else buyer_text(provider, amount, self.data["shop_phone"], txn_id, now()))
        payment = add_payment(dict(extract.parse_payment(text), paid_at=now()), source)[0]
        if order and source == "merchant" and not payment.order_id:
            link_payment(payment, order)
        self.db.session.flush()

    def restock(self, days_ago, number):
        """Once a month: fill the shelves from each supplier, and pay the usual bills."""
        self.demo.at(days_ago, 10)
        for n, supplier in enumerate(self.suppliers):
            lines = [(p, self.level[sku] - p.stock) for sku, p in self.products.items() if self.source[sku] == n and p.stock < self.level[sku]]
            if lines:
                self.demo.buy(supplier, lines, f"{self.data['receipts'][n]}{400 + number}", 1)
        for category, amount, note in self.data["monthly"]:
            self.demo.expense("paid", category, amount + self.rng.randint(0, 5) * 20, note)

    def order(self, customer, lines, source, terms="Advance + COD", **more):
        from module1.f01_orders.rules import make_order
        inside = "Dhaka" in customer.address
        more.setdefault("delivery", self.data["delivery"][0 if inside else 1])
        order = make_order(customer, lines, source, terms, **more)
        order.packaging = self.data["packaging"]
        return order

    def past_orders(self):
        """Five and a half ordinary months. Sales grow slowly, and the first customers buy again and again."""
        rng, demo, data = self.rng, self.demo, self.data
        from common.models import Payment
        days = sorted(rng.choices(range(16, 180), weights=range(260, 96, -1), k=data["past_orders"]), reverse=True)
        months = set()
        for number, ago in enumerate(days):
            block = ago // 30
            if block not in months:
                months.add(block)
                self.restock(min(block * 30 + 29, 182), 7 - block)
            demo.at(ago, rng.randint(9, 20), rng.randint(0, 59))
            regular = rng.random() < data["repeat_share"]
            customer = self.customers[rng.randrange(data["regulars"]) if regular else number % len(self.customers)]
            ready = [p for p in self.products.values() if p.available >= 3 and (p.expires is None or p.expires > START.date())]
            lines = [(p, min(rng.choice(data["quantities"]), p.available)) for p in rng.sample(ready, rng.choice(data["lines"]))]
            goods = sum(p.price * n for p, n in lines)
            discount = round(goods * .1, -1) if rng.random() < .15 else 0
            order = self.order(customer, lines, rng.choice(["chat", "chat", "manual", "form"]), discount=discount,
                               promised=demo.now().date() + timedelta(days=7))
            if number in data["cancelled"]:
                demo.step(order, "cancelled")
                continue
            order.advance = order.total if rng.random() < .35 else round(order.total * .3, -1)
            demo.at(ago, 20, rng.randint(0, 59))
            self.pay(order, order.advance, rng.choice(["bKash", "bKash", "Nagad", "Rocket"]))
            demo.step(order, "confirmed")
            demo.step(order, "packed")
            demo.at(ago - 1, 11, rng.randint(0, 59))
            demo.step(order, "dispatched", courier=rng.choice(["Pathao", "RedX", "Steadfast"]), tracking=f"TRK{10000 + number}", cod=str(order.due))
            demo.at(ago - rng.randint(3, 5), 15, rng.randint(0, 59))
            back = data["returned"].get(str(number))
            if back:                                               # [reason, can it be sold again]
                demo.step(order, "returned", reason=back[0], resellable="on" if back[1] else "")
                for refund in Payment.query.filter_by(order_id=order.id, direction="out"):
                    refund.status, refund.paid_at = "confirmed", demo.now()
                continue
            demo.step(order, "delivered")
            demo.at(ago - 8, 16)
            demo.settle(order, rng.choice([70, 80, 110, 130]))
        demo.at(45, 12)
        demo.expense("vat", "VAT", data["vat_paid"], "Earlier months")

    def last_days(self):
        """The last two weeks, written one by one in shop.json: every situation that the website can show."""
        from common.rules import add_refund
        from module1.f01_orders.rules import split_installments
        from module1.f03_inventory.rules import move_stock
        from common import models as m
        from flask import g
        demo, data = self.demo, self.data
        for ago, supplier, receipt, paid, due_in, lines in data["bills"]:
            demo.at(ago, 10)
            demo.buy(self.suppliers[supplier], [(self.products[sku], n) for sku, n in lines.items()], receipt, paid, due_in)
        for row in data["recent"]:
            ago = row["ago"]
            demo.at(ago, 9 if ago == 0 else 13)
            lines = [(self.products[sku], n) for sku, n in row["items"].items()]
            promised = START.date() + timedelta(days=row["promised"]) if "promised" in row else None
            order = self.order(self.customers[row["customer"]], lines, row.get("source", "chat"), row.get("terms", "Advance + COD"),
                               advance=row.get("advance", 0), promised=promised, discount=row.get("discount", 0))
            for hour, source, provider, amount, txn_id in row.get("payments", []):
                demo.at(ago, hour)
                self.pay(order, order.total if amount == "total" else amount, provider, txn_id, source)
            if "installments" in row:
                split_installments(order, row["installments"], promised)
            steps = ["confirmed", "packed", "dispatched", "delivered", "returned"]
            for n, status in enumerate(steps[:steps.index(row["status"]) + 1] if "status" in row else []):
                demo.at(max(ago - max(n - 1, 0), 0), 17)
                demo.step(order, status, courier=row.get("courier", "Pathao"), tracking=f"TRK2{order.code[3:]}", cod=str(order.due),
                          reason=row.get("reason", ""), resellable="on")
            if "refund" in row:
                add_refund(order, *row["refund"])
        for ago, provider, amount, sender, txn_id in data["unknown_payments"]:
            demo.at(ago, 12)
            self.pay(None, amount, provider, txn_id, sender=sender)
        demo.at(1, 9)
        for category, amount, note, due_in in data["due"]:
            demo.expense("paid" if due_in is None else "due", category, amount, note, due_in=due_in)
        for sku, counted in data["counted"].items():               # the shelf was counted, and something was missing
            product = self.products[sku]
            move_stock(product, counted - product.stock, "stock count", counted=counted)
        supplier, receipt, lines = data["draft"]
        draft = m.Purchase(user_id=g.user.id, supplier=self.suppliers[supplier], receipt_no=receipt, created=demo.now(), status="draft")
        for sku, n in lines.items():
            draft.items.append(m.PurchaseItem(product_id=self.products[sku].id, qty=n, cost=self.products[sku].cost))
        self.db.session.add(draft)


def pack(folder):
    """Build the demo shop and all sample shops in a temporary database, and save each one as a file in this folder.
    It runs as a program of its own, because one program can only have one database open."""
    file = Path(folder) / "build.db"
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{file.as_posix()}", SECRET_KEY="only-for-building", DEMO_SHOP="1", ADMIN_EMAIL="", ADMIN_PASSWORD="", HTTPS="")
    subprocess.run([sys.executable, "-m", "common.sample_shops", "pack", str(folder)], env=env, cwd=HERE, check=True)


def pack_all(folder):
    from flask import g
    from app import app                                            # makes the demo shop too
    from common.core import now
    from common.settings import shop_text
    from common.models import User
    with app.test_request_context():
        for kind in KINDS:
            fill(kind, start=now()).cloud_ocr = True               # online, images are read by OCR.space
        names = {load(kind)["email"]: kind for kind in KINDS}
        for user in User.query.all():
            g.user = user
            owner = {c.name: getattr(user, c.name) for c in User.__table__.columns if c.name not in ("id", "pw", "created")}
            data = dict(json.loads(shop_text()), owner=owner, created=user.created.isoformat())
            (Path(folder) / f"{names.get(user.email, 'demo')}.json").write_text(json.dumps(data, default=str), encoding="utf-8")


def main():
    if sys.argv[1:2] == ["pack"]:                                  # only `flask shops` uses this
        return pack_all(sys.argv[2])
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    if kind not in KINDS:
        raise SystemExit("Choose a shop:  python -m common.sample_shops " + " | ".join(KINDS))
    if "build" not in sys.argv:
        with socket.socket() as line:
            if line.connect_ex(("127.0.0.1", 5001)) == 0:
                raise SystemExit("Port 5001 is in use. Stop the site that is running (Ctrl + C in its window), then try again.")
    file = HERE / "instance" / f"shop_{kind}.db"
    # set before the website is imported. These win over the same lines in .env, so your own database stays closed
    os.environ.update(DATABASE_URL=f"sqlite:///{file.as_posix()}", DEMO_SHOP="", ADMIN_EMAIL="", ADMIN_PASSWORD="", HTTPS="", ONE_SHOP="1",
                      SECRET_KEY=f"demo-only-{kind}")             # its own key: a sign-in here never opens another shop
    file.parent.mkdir(exist_ok=True)
    from app import app
    from common.models import User
    with app.test_request_context():
        new = not User.query.first()                              # fill() saves once, at the end, so a stopped build is still empty
        if new:
            print("Making the shop. This takes about 15 seconds the first time.")
            fill(kind)
    print(f"{file.name} {'made' if new else 'found'}. Sign in as {load(kind)['email']}. The password is PASSWORD in common/sample_shops.py.")
    if "build" not in sys.argv:
        app.run(port=5001)


if __name__ == "__main__":
    main()
