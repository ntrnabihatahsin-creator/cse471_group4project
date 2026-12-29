"""Database tables. Totals, dues, stock and profit are calculated here, never typed in twice."""
from datetime import timedelta

from common.core import db, now, today

Money = db.Numeric(12, 2, asdecimal=False)
STATUSES = ["new", "confirmed", "packed", "dispatched", "delivered", "returned", "cancelled"]


def key(table, **options):
    return db.Column(db.Integer, db.ForeignKey(table + ".id"), index=True, **options)


class User(db.Model):
    """One shop owner (or the admin) and the shop's settings."""
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    pw = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), default="owner")
    shop = db.Column(db.String(80), default="My shop")
    owner_name = db.Column(db.String(80), default="")
    created = db.Column(db.DateTime, default=now)
    is_demo = db.Column(db.Boolean, default=False)
    # money settings
    opening_cash = db.Column(Money, default=0)
    vat_rate = db.Column(db.Float, default=0)
    vat_day = db.Column(db.Integer, default=15)           # VAT for a month is due on this day of the next
    target_margin = db.Column(db.Float, default=30)
    wallet_fee_pct = db.Column(db.Float, default=1.85)
    profit_goal = db.Column(Money, default=0)             # what the owner wants to earn in a month
    courier_fee = db.Column(Money, default=0)             # usual fee, used until the courier settles
    providers = db.Column(db.String(200), default="bKash,Nagad,Rocket,Cash")
    couriers = db.Column(db.String(200), default="Pathao,RedX,Steadfast")
    # automation settings
    auto_match = db.Column(db.Boolean, default=True)
    cloud_ocr = db.Column(db.Boolean, default=True)       # read images online; every upload place says so, Settings turns it off
    notify_email = db.Column(db.String(120), default="")
    notify_alerts = db.Column(db.Boolean, default=True)
    notify_monthly = db.Column(db.Boolean, default=True)
    google_form_id = db.Column(db.String(120), default="")
    google_sheet_id = db.Column(db.String(120), default="")
    api_key = db.Column(db.String(64), unique=True)
    # for the admin page
    paused = db.Column(db.Boolean, default=False)         # the admin stopped this shop; its records stay
    last_seen = db.Column(db.Date)                        # the last day the owner used the website


class Customer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    name = db.Column(db.String(80))
    phone = db.Column(db.String(20), index=True)
    address = db.Column(db.String(200), default="")
    orders = db.relationship("Order", backref=db.backref("customer", lazy="joined"), lazy="selectin")

    @property
    def returns(self):
        return sum(o.status == "returned" for o in self.orders)


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    sku = db.Column(db.String(40))
    name = db.Column(db.String(80))
    variant = db.Column(db.String(40), default="")
    cost = db.Column(Money, default=0)
    price = db.Column(Money, default=0)
    stock = db.Column(db.Integer, default=0)              # physical stock
    low = db.Column(db.Integer, default=3)
    active = db.Column(db.Boolean, default=True)
    expires = db.Column(db.Date)                          # for goods that go bad, such as cosmetics

    @property
    def label(self):
        return f"{self.name} {self.variant or ''}".strip()

    @property
    def reserved(self):
        """Promised to confirmed or packed orders, but still on the shelf."""
        total = db.session.query(db.func.sum(OrderItem.qty)).join(Order).filter(
            OrderItem.product_id == self.id, Order.status.in_(["confirmed", "packed"])).scalar()
        return total or 0

    @property
    def available(self):
        return self.stock - self.reserved


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    customer_id = key("customer")
    code = db.Column(db.String(20), index=True)
    status = db.Column(db.String(12), default="new", index=True)
    source = db.Column(db.String(20), default="manual")   # manual | chat | form | api
    source_ref = db.Column(db.String(120), default="")    # Google Form response id, stops double import
    terms = db.Column(db.String(120), default="")
    advance = db.Column(Money, default=0)                 # promised, not received
    promised = db.Column(db.Date)
    reminded_on = db.Column(db.Date)                      # the last day the owner prepared a reminder
    reminders = db.Column(db.Integer, default=0)          # on how many days
    address = db.Column(db.String(200), default="")       # where this order goes; the customer may have moved since
    delivery = db.Column(Money, default=0)                # delivery charge the customer pays (courier_fee is what the shop pays)
    discount = db.Column(Money, default=0)
    vat_rate = db.Column(db.Float)                        # the shop's VAT % on the day of the order, so a new rate never changes old sales
    created = db.Column(db.DateTime, default=now, index=True)
    courier = db.Column(db.String(40), default="")
    tracking = db.Column(db.String(60), default="")
    cod_amount = db.Column(Money, default=0)
    courier_fee = db.Column(Money, default=0)
    packaging = db.Column(Money, default=0)
    dispatched_on = db.Column(db.Date)
    settled_on = db.Column(db.Date)
    deducted = db.Column(db.Boolean, default=False)       # stock has left the shelf
    return_reason = db.Column(db.String(120), default="")
    resellable = db.Column(db.Boolean, default=True)
    items = db.relationship("OrderItem", backref="order", cascade="all, delete-orphan", lazy="selectin")
    payments = db.relationship("Payment", backref="order", lazy="selectin")
    installments = db.relationship("Installment", backref="order", cascade="all, delete-orphan",
                                   lazy="selectin", order_by="Installment.due_on")

    def _sum(self, direction, verified=True, held=None):
        return round(sum(p.amount for p in self.payments
                         if p.direction == direction and p.status == "confirmed" and p.verified == verified
                         and (held is None or p.held == held)), 2)

    @property
    def goods(self):
        """The products alone."""
        return round(sum(i.qty * i.price for i in self.items), 2)

    @property
    def total(self):
        """What the customer pays: products, minus the discount, plus delivery."""
        return round(self.goods - (self.discount or 0) + (self.delivery or 0), 2)

    @property
    def paid(self):
        """Settled by the customer, including cash the courier is still holding."""
        return self._sum("in")

    @property
    def held(self):
        return self._sum("in", held=True)

    @property
    def received(self):
        """Money that really reached the owner."""
        return self._sum("in", held=False)

    @property
    def pending(self):
        return self._sum("in", verified=False)

    @property
    def refunded(self):
        return self._sum("out")

    @property
    def active(self):
        return self.status not in ("cancelled", "returned")

    @property
    def due(self):
        return round(max(self.total - self.paid, 0), 2) if self.active else 0

    @property
    def due_date(self):
        return self.promised or self.created.date() + timedelta(days=7)

    @property
    def schedule(self):
        """[(date, amount still due)]. Money received fills the earliest installment first."""
        if self.due <= 0:
            return []
        if not self.installments:
            return [(self.due_date, self.due)]
        rows, paid = [], self.total - self.due
        first = self.total - sum(i.amount for i in self.installments)   # part due before installments
        parts = ([(self.created.date(), first)] if first > 0.009 else []) + \
                [(i.due_on, i.amount) for i in self.installments]
        for due_on, amount in parts:
            covered = min(paid, amount)
            paid -= covered
            if amount - covered > 0.009:
                rows.append((due_on, round(amount - covered, 2)))
        return rows


class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = key("order")
    product_id = key("product")
    name = db.Column(db.String(130))
    qty = db.Column(db.Integer, default=1)
    price = db.Column(Money, default=0)                   # price and cost on the day of the order
    cost = db.Column(Money, default=0)
    product = db.relationship("Product", lazy="joined")


class Installment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = key("order")
    due_on = db.Column(db.Date)
    amount = db.Column(Money)


class Payment(db.Model):
    """The one payment ledger: customer payments (in) and refunds (out)."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    order_id = key("order")
    txn_id = db.Column(db.String(30), default="")
    txn_key = db.Column(db.String(30), default="", index=True)   # look-alike letters made equal
    amount = db.Column(Money, default=0)
    provider = db.Column(db.String(20), default="")
    sender = db.Column(db.String(20), default="")
    paid_at = db.Column(db.DateTime, default=now, index=True)
    source = db.Column(db.String(20), default="merchant")        # merchant | buyer | courier
    verified = db.Column(db.Boolean, default=True)
    status = db.Column(db.String(10), default="confirmed")       # confirmed | pending | rejected
    direction = db.Column(db.String(4), default="in")
    held = db.Column(db.Boolean, default=False)                  # cash still with the courier
    note = db.Column(db.String(160), default="")
    proofs = db.relationship("Proof", backref="payment", lazy="selectin")


class Proof(db.Model):
    """Every message or screenshot text that was submitted. The image itself is never stored."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    payment_id = key("payment")
    source = db.Column(db.String(10))                     # buyer | merchant
    txn_id = db.Column(db.String(30), default="")
    amount = db.Column(Money, default=0)
    provider = db.Column(db.String(20), default="")
    sender = db.Column(db.String(20), default="")
    text = db.Column(db.Text, default="")
    reused = db.Column(db.Boolean, default=False)
    at = db.Column(db.DateTime, default=now)

    @property
    def result(self):
        """The payment proof check shown to the owner."""
        payment = self.payment
        if payment.status == "rejected":
            return "Rejected"
        if not (self.txn_id or payment.txn_id):              # the owner may have added the ID later
            return "No transaction ID"
        if abs(payment.amount - self.amount) > 0.009:
            return "Amount differs"
        if self.reused:
            return "ID already used"
        return "Confirmed" if payment.verified else "Not confirmed yet"


class StockMove(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    product_id = key("product")
    qty = db.Column(db.Integer)
    reason = db.Column(db.String(80))
    counted = db.Column(db.Integer)                       # filled for a stock count
    at = db.Column(db.DateTime, default=now)
    product = db.relationship("Product", lazy="joined")


class Supplier(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    name = db.Column(db.String(80))
    phone = db.Column(db.String(20), default="")
    purchases = db.relationship("Purchase", backref=db.backref("supplier", lazy="joined"), lazy="selectin")

    @property
    def payable(self):
        return round(sum(p.due for p in self.purchases if p.status == "received"), 2)


class Purchase(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    supplier_id = key("supplier")
    status = db.Column(db.String(10), default="draft")    # draft | received
    receipt_no = db.Column(db.String(40), default="")
    receipt_text = db.Column(db.Text, default="")
    due_on = db.Column(db.Date)
    created = db.Column(db.DateTime, default=now)
    items = db.relationship("PurchaseItem", backref="purchase", cascade="all, delete-orphan", lazy="selectin")
    payments = db.relationship("SupplierPayment", backref="purchase", lazy="selectin",
                               order_by="SupplierPayment.paid_on")

    @property
    def total(self):
        return round(sum(i.qty * i.cost for i in self.items), 2)

    @property
    def paid(self):
        return round(sum(p.amount for p in self.payments), 2)

    @property
    def due(self):
        return round(max(self.total - self.paid, 0), 2)


class PurchaseItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    purchase_id = key("purchase")
    product_id = key("product")
    qty = db.Column(db.Integer)
    cost = db.Column(Money)
    product = db.relationship("Product", lazy="joined")


class SupplierPayment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    purchase_id = key("purchase")
    amount = db.Column(Money)
    method = db.Column(db.String(20), default="Cash")
    txn_id = db.Column(db.String(30), default="")
    note = db.Column(db.String(300), default="")          # receipt number or message text
    paid_on = db.Column(db.Date, default=today)


class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    kind = db.Column(db.String(10), default="paid")       # paid | due | vat (remitted) | adjust
    category = db.Column(db.String(40))
    note = db.Column(db.String(120), default="")
    amount = db.Column(Money)
    vat_input = db.Column(Money, default=0)
    product_id = key("product")                           # advertising for one product
    due_on = db.Column(db.Date)                           # stays after paying: the cost belongs to this month
    paid_on = db.Column(db.Date, index=True)              # the day the cash left
    repeat_day = db.Column(db.Integer, default=0)         # 1 to 31: the next bill is made for this day every month
    product = db.relationship("Product")

    @property
    def cost_day(self):
        """The day that decides the month of this cost: the due date of a bill, or else the day it was paid."""
        return self.paid_on if self.kind in ("vat", "adjust") else self.due_on or self.paid_on


class Resolution(db.Model):
    """What the owner decided about a discrepancy."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    key = db.Column(db.String(60))
    title = db.Column(db.String(200), default="")
    note = db.Column(db.String(200), default="")
    closed = db.Column(db.Boolean, default=True)
    at = db.Column(db.DateTime, default=now)


class Audit(db.Model):
    """Who changed what and when. Never edited."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    action = db.Column(db.String(60))
    detail = db.Column(db.String(250))
    at = db.Column(db.DateTime, default=now)


class SentMail(db.Model):
    """Stops the same alert or monthly report from being sent twice."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = key("user")
    kind = db.Column(db.String(10))                       # alerts | monthly
    period = db.Column(db.String(10))                     # 2026-12-22 or 2026-11
    result = db.Column(db.String(200))
    ok = db.Column(db.Boolean, default=False)
    at = db.Column(db.DateTime, default=now)
