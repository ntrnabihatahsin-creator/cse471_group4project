"""Demonstration shop: six months of made-up records.

Everything is created through the same rules as real work (make_order, add_payment, set_status ...),
so the demo can never show a total that the website itself would not calculate.
All names, phone numbers and transaction IDs are fictional.

    flask demo            make the demo shop, or reset it
    flask demo clothing   the same for one sample shop, only on a laptop
    flask shops           put the demo shop and the five sample shops in the database that .env names
"""
import json
import os
import random
import secrets
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import click
from flask import g
from werkzeug.security import generate_password_hash

from common import models as m
from common.core import app, db, now, ONLINE
from common.rules import add_refund
from module1.f01_orders.rules import find_customer, make_order, split_installments
from module1.f02_payments.rules import add_payment, link_payment
from module1.f03_inventory.rules import move_stock
from module2.f04_fulfilment.rules import set_status

NAMES = ["Ayesha Rahman", "Tanvir Hossain", "Nusrat Jahan", "Sabbir Ahmed", "Farhana Akter", "Imran Kabir", "Mim Chowdhury",
         "Rafiul Islam", "Sadia Sultana", "Jubayer Khan", "Tahmina Begum", "Arif Mahmud", "Lamia Haque", "Shuvo Das",
         "Rumana Parvin", "Nayeem Uddin"]
AREAS = ["Mirpur 10, Dhaka", "Uttara Sector 7, Dhaka", "Dhanmondi 27, Dhaka", "Agrabad, Chattogram", "Zindabazar, Sylhet",
         "Khalishpur, Khulna", "Shaheb Bazar, Rajshahi", "Mohammadpur, Dhaka"]
PRODUCTS = [("KRT-RED", "Red Kurti", "M", 520, 950), ("KRT-BLU", "Blue Kurti", "L", 540, 980), ("SRE-JAM", "Jamdani Saree", "", 2100, 3400),
            ("SCF-COT", "Cotton Scarf", "", 140, 280), ("BAG-JUT", "Jute Tote Bag", "", 230, 450), ("PNJ-WHT", "White Panjabi", "42", 760, 1350),
            ("EAR-BRS", "Brass Earrings", "", 90, 240), ("KTH-QLT", "Nakshi Kantha Quilt", "", 1700, 2350)]
DEMO_EMAIL = "demo@reconcilex.example"
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def find_demo():
    return m.User.query.filter_by(email=DEMO_EMAIL, is_demo=True).first()


def ensure_demo():
    """Make the demo shop once. An existing one is left alone."""
    user = find_demo()
    if not user:
        user = m.User(email=DEMO_EMAIL, pw="!", role="owner", is_demo=True, cloud_ocr=True)      # "!" can never match a password
        db.session.add(user)
        db.session.commit()
        reset_demo(user)
    return user


def reset_demo(user):
    """Clear the demo shop, or one of the sample shops, and build it again. It refuses to touch any other shop."""
    from common import sample_shops
    from common.settings import shop_rows, TABLES
    kind = sample_shops.kind_of(user.email)
    if not kind and user.email != DEMO_EMAIL:
        raise RuntimeError("Only the demo shop and the sample shops can be reset.")
    g.user = user
    with sample_shops.MAKING:                                      # one at a time, also when the button is pressed twice
        for model in reversed(TABLES + [m.SentMail]):
            ids = [row.id for row in shop_rows(model)]
            if ids:
                model.query.filter(model.id.in_(ids)).delete(synchronize_session=False)
        db.session.expire_all()
        try:
            if kind:
                sample_shops.build(kind, user)
                user.pw, user.is_demo = generate_password_hash(sample_shops.PASSWORD), False
            else:
                build(user)
            db.session.commit()                                    # old records go and new ones come together, or nothing changes
        finally:
            g.pop("clock", None)


@app.cli.command("demo")
@click.argument("kind", default="")
def demo_command(kind):
    """Make or reset the demo shop, or one sample shop: flask demo clothing"""
    from common import sample_shops
    if not kind:
        existing = find_demo()
        if existing:
            reset_demo(existing)
        else:
            ensure_demo()
        print("The demo shop is ready.")
        return
    if ONLINE or kind not in sample_shops.KINDS:
        raise click.ClickException("Only on a laptop. Choose one of: " + ", ".join(sample_shops.KINDS))
    user = m.User.query.filter_by(email=sample_shops.load(kind)["email"]).first()
    if user:
        click.confirm(f"Remove everything you added to {user.shop}, and start it again?", abort=True)
        reset_demo(user)
    else:
        user = sample_shops.fill(kind)
    print(f"{user.shop} is ready.")


@app.cli.command("shops")
def shops_command():
    """Fill one database with six shops. Shops that are already there are left alone, and nothing is ever deleted."""
    from common import sample_shops
    password = os.environ.get("SHOPS_PASSWORD", "")
    if len(password) < 10 or password == sample_shops.PASSWORD:
        raise click.ClickException("First set SHOPS_PASSWORD in .env: a new password of at least 10 characters for the five owners.")
    place = db.engine.url
    click.echo(f"Database: {place.host or place.database}")            # the address only, never the password
    missing = []
    for name in ("demo", *sample_shops.KINDS):
        email = DEMO_EMAIL if name == "demo" else sample_shops.load(name)["email"]
        if m.User.query.filter_by(email=email).first():
            click.echo(f"{email}: already there, not changed")
        else:
            missing.append((name, email))
    if not missing:
        return
    click.echo("Building the shops on this computer first. This takes about half a minute ...")
    from common.settings import put_rows
    with tempfile.TemporaryDirectory() as folder:                      # thousands of small steps are slow over the internet
        sample_shops.pack(folder)
        for name, email in missing:
            data = json.loads((Path(folder) / f"{name}.json").read_text(encoding="utf-8"))
            g.user = m.User(**data["owner"], created=datetime.fromisoformat(data["created"]),
                            pw="!" if name == "demo" else generate_password_hash(password))
            db.session.add(g.user)
            db.session.flush()
            put_rows(data["tables"])
            db.session.commit()                                        # one shop is saved as a whole, or not at all
            click.echo(f"{email}: ready")


# ---------------------------------------------------------------- building
def at(days_ago, hour=12, minute=0):
    """Move the clock, so that new records get a date in the past."""
    g.clock = datetime.combine(START.date() - timedelta(days=days_ago), datetime.min.time()) + timedelta(hours=hour, minutes=minute)
    if g.clock > START:
        g.clock = START
    return g.clock


def wallet_text(amount, phone, txn, provider="bKash"):
    when = f"{now():%d/%m/%Y %H:%M}"
    if provider == "Nagad":
        return f"Money Received. Amount: Tk {amount:.2f} Sender: {phone} TxnID: {txn} {when}"
    return f"You have received Tk {amount:,.2f} from {phone}. Fee Tk 0.00. TrxID {txn} at {when}"


def pay(order, amount, rng, source="merchant", txn=None, provider="bKash", phone=None):
    from common.extract import parse_payment
    txn = txn or "D" + "".join(rng.choice(LETTERS) for _ in range(8)) + str(rng.randint(2, 9))
    fields = parse_payment(wallet_text(amount, phone or order.customer.phone, txn, provider))
    payment, _, _ = add_payment(dict(fields, paid_at=now()), source)
    if order and source == "merchant" and not payment.order_id:
        link_payment(payment, order)
    db.session.flush()
    return payment


def step(order, status, **form):
    set_status(order, status, form)
    db.session.flush()


def settle(order, fee):
    for payment in order.payments:
        if payment.held:
            payment.held, payment.paid_at = False, now()
    order.courier_fee, order.settled_on = fee, now().date()


def buy(supplier, lines, receipt, paid, due_in=None):
    purchase = m.Purchase(user_id=g.user.id, supplier=supplier, status="received", receipt_no=receipt, created=now(),
                          receipt_text=f"{supplier.name}\nReceipt {receipt}\n" + "\n".join(f"{p.label} {n} x {p.cost:g} = {n * p.cost:g}" for p, n in lines),
                          due_on=now().date() + timedelta(days=due_in) if due_in else None)
    for product, qty in lines:
        purchase.items.append(m.PurchaseItem(product_id=product.id, qty=qty, cost=product.cost))
    db.session.add(purchase)
    db.session.flush()
    for product, qty in lines:
        move_stock(product, qty, f"purchase #{purchase.id}")
    if paid:
        amount = round(purchase.total * paid, 2)
        db.session.add(m.SupplierPayment(user_id=g.user.id, purchase=purchase, amount=amount, method="bKash", txn_id="D" + receipt.replace("-", ""),
                                         note=f"Paid for receipt {receipt}", paid_on=now().date()))


def expense(kind, category, amount, note="", product=None, due_in=None, vat_input=0):
    date = now().date()
    db.session.add(m.Expense(user_id=g.user.id, kind=kind, category=category, amount=amount, note=note, vat_input=vat_input,
                             product_id=product.id if product else None, paid_on=None if kind == "due" else date,
                             due_on=date + timedelta(days=due_in) if due_in is not None else None))


START = None


def build(user):
    global START
    g.pop("clock", None)
    START = now()
    rng = random.Random(471)                                       # the same "random" shop every time
    user.shop, user.opening_cash, user.vat_rate, user.target_margin = "Nokshi Corner", 60000, 5, 30
    user.courier_fee, user.wallet_fee_pct, user.vat_day, user.auto_match = 80, 1.85, 15, True
    user.notify_email, user.api_key = "", user.api_key or secrets.token_hex(24)
    user.created = at(185)

    products = []
    for sku, name, variant, cost, price in PRODUCTS:
        product = m.Product(user_id=user.id, sku=sku, name=name, variant=variant, cost=cost, price=price, low=5, stock=0, active=True)
        db.session.add(product)
        db.session.flush()
        move_stock(product, 8, "opening stock")
        products.append(product)
    craft = m.Supplier(user_id=user.id, name="Tangail Craft House (Demo)", phone="01700000901")
    textile = m.Supplier(user_id=user.id, name="Narsingdi Textile (Demo)", phone="01700000902")
    db.session.add_all([craft, textile])
    db.session.flush()

    # --- five and a half ordinary months; sales grow slowly
    days = sorted(rng.choices(range(16, 180), weights=range(260, 96, -1), k=96), reverse=True)
    month_done = set()
    for number, ago in enumerate(days):
        block = ago // 30
        if block not in month_done:                                # at the start of each month: restock and pay the bills
            month_done.add(block)
            first = min(block * 30 + 29, 182)
            at(first, 10)
            refill = lambda numbers, level: [(products[i], level - products[i].stock) for i in numbers if products[i].stock < level]
            for supplier, numbers, level, receipt in ((textile, (0, 1, 3, 5), 16, "NT-"), (craft, (2, 4, 6, 7), 13, "TC-")):
                if refill(numbers, level):
                    buy(supplier, refill(numbers, level), f"{receipt}{400 + block}", 1)
            expense("paid", "Rent", 6000, "Storage room")
            expense("paid", "Internet", 1050, "Home broadband", vat_input=50)
            expense("paid", "Advertising", 1500 + 100 * (6 - block), "Facebook boost")
        at(ago, rng.randint(10, 20), rng.randint(0, 59))
        who = rng.randrange(len(NAMES))
        customer = find_customer(NAMES[who], f"0170000{1001 + who}", AREAS[who % len(AREAS)])
        lines = [(p, rng.choice([1, 1, 2])) for p in rng.sample(products, rng.choice([1, 1, 2])) if p.available >= 2]
        if not lines:
            continue
        order = make_order(customer, lines, rng.choice(["chat", "chat", "manual", "form"]), "Advance + COD", promised=now().date() + timedelta(days=7))
        order.packaging = 20
        full = rng.random() < .35
        advance = order.total if full else round(order.total * .3, -1)
        order.advance = advance
        at(ago, 21)
        pay(order, advance, rng, provider=rng.choice(["bKash", "bKash", "Nagad"]))
        step(order, "confirmed")
        step(order, "packed")
        at(ago - 1, 11)
        step(order, "dispatched", courier=rng.choice(["Pathao", "RedX", "Steadfast"]), tracking=f"DM{10000 + number}", cod=str(order.due))
        at(ago - 4, 15)
        if number in (9, 27, 44):                                  # a few returns
            step(order, "returned", reason="Wrong size", resellable="on")
            for payment in [p for p in order.payments if p.direction == "out"]:
                payment.status, payment.paid_at = "confirmed", now()
            continue
        step(order, "delivered")
        at(ago - 8, 16)
        settle(order, rng.choice([70, 80, 110, 130]))
    at(45, 12)
    expense("vat", "VAT", 1500, "Earlier months")

    # --- the last days: one example of every situation the website can show
    def new(ago, who, lines, source="chat", **more):
        at(ago, 13)
        customer = find_customer(NAMES[who], f"0170000{1001 + who}", AREAS[who % len(AREAS)])
        order = make_order(customer, [(products[i], n) for i, n in lines], source, more.pop("terms", "Advance + COD"), **more)
        order.packaging = 20
        return order

    at(13, 10)
    buy(textile, [(products[0], 10), (products[1], 10), (products[5], 6), (products[3], 12)], "NT-412", .5, due_in=16)
    buy(craft, [(products[2], 3), (products[4], 10), (products[6], 10), (products[7], 3)], "TC-712", .4, due_in=10)
    expense("paid", "Advertising", 900, "Saree video boost", product=products[2])

    late = new(12, 0, [(0, 2), (3, 1)], advance=300, promised=START.date() - timedelta(days=4))          # payment overdue
    at(12, 14); pay(late, 300, rng); step(late, "confirmed")
    plan = new(10, 2, [(7, 2)], "manual", terms="3 installments")                                        # installments
    at(10, 15); split_installments(plan, 3, START.date() - timedelta(days=2)); step(plan, "confirmed")
    slow = new(9, 5, [(5, 1)])                                                                           # delivery delayed
    step(slow, "confirmed"); step(slow, "packed"); at(9, 17); step(slow, "dispatched", courier="RedX", tracking="DM20001", cod=str(slow.due))
    held = new(6, 7, [(4, 3)])                                                                           # courier holds the cash
    step(held, "confirmed"); step(held, "packed"); at(5, 11); step(held, "dispatched", courier="Pathao", tracking="DM20002", cod=str(held.due))
    at(2, 16); step(held, "delivered")
    refund = new(6, 8, [(1, 1)])                                                                         # refund waiting
    at(6, 14); pay(refund, refund.total, rng); add_refund(refund, 150, "Colour was slightly different")
    step(refund, "confirmed"); step(refund, "packed"); at(5, 12); step(refund, "dispatched", courier="Steadfast", tracking="DM20003", cod="0")
    at(3, 12); step(refund, "delivered")
    fake = new(4, 9, [(2, 1)], advance=1000)                                                             # proof without a wallet record
    at(4, 14); pay(fake, 1000, rng, "buyer", "DFAKE73Q92")
    differs = new(3, 10, [(6, 2), (3, 1)])                                                               # screenshot shows another amount
    at(3, 15); pay(differs, differs.total, rng, "buyer", "DAMT58KX24"); at(3, 16); pay(differs, 160, rng, "merchant", "DAMT58KX24")
    reuse = new(2, 11, [(0, 1)])                                                                         # the same proof sent twice
    at(2, 14); pay(reuse, reuse.total, rng, "merchant", "DUSED64RP3"); pay(reuse, reuse.total, rng, "buyer", "DUSED64RP3")
    at(1, 18); pay(reuse, reuse.total, rng, "buyer", "DUSED64RP3")
    at(1, 12); add_payment(dict(txn_id="DLOST29HV7", amount=500, provider="Nagad", sender="01700009999", paid_at=now(),
                                text=wallet_text(500, "01700009999", "DLOST29HV7", "Nagad")), "merchant")  # payment without an order
    packed = new(1, 3, [(1, 1), (6, 1)]); step(packed, "confirmed"); step(packed, "packed")
    waiting = new(1, 12, [(3, 2)], "form"); step(waiting, "confirmed")
    new(0, 13, [(4, 1), (6, 2)])
    at(1, 9)
    expense("due", "Rent", 6000, "Storage room", due_in=4)
    expense("due", "Advertising", 1800, "Facebook boost", due_in=6)
    counted = products[6]
    move_stock(counted, 3 - counted.stock, "stock count", counted=3)                                     # low stock and a count difference
    draft = m.Purchase(user_id=user.id, supplier=craft, receipt_no="TC-713", created=now(), status="draft")
    draft.items.append(m.PurchaseItem(product_id=counted.id, qty=30, cost=counted.cost))
    db.session.add(draft)
