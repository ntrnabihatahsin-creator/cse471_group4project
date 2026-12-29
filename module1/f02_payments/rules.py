"""F02 rules: saving, checking and confirming a payment, and linking it to an order."""
import re
from datetime import timedelta

from flask import g

from common.core import audit, BadInput, db, now, q, tk
from common.loader import use
from common.models import Payment, Proof


def txn_key(txn_id):
    """0 and O, or 1, I and L, look the same in a screenshot. Compare IDs as if they were equal."""
    return (txn_id or "").upper().replace("O", "0").replace("I", "1").replace("L", "1")


def check_payment(txn_id, paid_at=None):
    """Refuse values that cannot be right. An empty ID is allowed: that payment waits in Proofs for its ID."""
    if txn_id and not re.fullmatch(r"[A-Za-z0-9-]{4,30}", txn_id):
        raise BadInput("A transaction ID has 4 or more letters and numbers, without spaces or signs.")
    if paid_at and paid_at > now() + timedelta(hours=1):
        raise BadInput("The payment date is in the future. Check the date.")


LOOK_ALIKE = str.maketrans("S5B8Z2G6", "55882266")


def find_misread(same_id, amount, merchant):
    """A screenshot may show 5 as S or 8 as B. Then the customer's proof and the wallet record get different IDs.
    Join them only when the amount is equal, one side is waiting, and nothing else in the ID is different."""
    waiting = db.or_(Payment.verified.is_(False), Payment.source == "buyer") if merchant else Payment.verified.is_(True)
    for p in q(Payment).filter_by(direction="in", amount=amount, status="confirmed").filter(waiting):
        if p.txn_key.translate(LOOK_ALIKE) == same_id.translate(LOOK_ALIKE):
            return p
    return None


def add_payment(data, source, order=None, allow_over=False):
    """Save one message. The same transaction never counts twice.

    source 'merchant' = the owner's own wallet record, which proves the money arrived.
    source 'buyer'    = a customer's screenshot, which stays pending until a merchant record agrees.
    order             = the order that the owner chose. Without it, the site looks for a clear match by itself.
    Returns (payment, message, colour).
    """
    amount, txn_id = data["amount"], (data.get("txn_id") or "").upper()
    provider, sender = data.get("provider") or "Other", data.get("sender") or ""
    if amount <= 0:
        raise BadInput("Enter an amount above zero.")
    check_payment(txn_id, data.get("paid_at"))
    merchant = source == "merchant"
    cash = provider.lower() == "cash"
    if cash and not txn_id:                                  # cash has no ID, the owner's word confirms it
        txn_id = f"CASH-{q(Payment).count() + 1}"
    same_id = txn_key(txn_id)
    payment = q(Payment).filter(Payment.txn_key == same_id, Payment.direction == "in",
                                Payment.status != "rejected").first() if same_id else None
    if same_id and not payment:
        payment = find_misread(same_id, amount, merchant)
    rejected = bool(same_id) and not payment and q(Payment).filter_by(txn_key=same_id, direction="in", status="rejected").first() is not None
    reused = rejected and not merchant                       # a rejected proof that comes back is shown as used before

    if not payment:
        payment = Payment(user_id=g.user.id, txn_id=txn_id, txn_key=same_id, amount=amount, provider=provider,
                          sender=sender, paid_at=data.get("paid_at") or now(), source=source,
                          verified=merchant and bool(txn_id))
        db.session.add(payment)
        db.session.flush()
        audit("payment.add", f"{txn_id or 'No ID'} {tk(amount)} from {source}")
        result = (("You rejected this ID before. Review it before you trust it.", "danger") if rejected else
                  ("Payment saved.", "success") if payment.verified else
                  ("Payment saved. It has no transaction ID, so add the ID in Proofs.", "warning") if not txn_id else
                  ("Payment saved. It does not count until you confirm it.", "warning"))
    elif merchant and not payment.verified:                  # the merchant record is the truth
        differs = abs(payment.amount - amount) > 0.009
        payment.verified, payment.source = True, "merchant"
        payment.txn_id, payment.txn_key, payment.amount = txn_id, same_id, amount
        payment.paid_at = data.get("paid_at") or payment.paid_at
        payment.sender, payment.provider = sender or payment.sender, provider
        audit("payment.verify", f"{txn_id} {tk(amount)}")
        result = (("Verified, but the buyer's screenshot shows a different amount.", "warning") if differs
                  else ("Verified the pending payment.", "success"))
    elif merchant:
        if abs(payment.amount - amount) > 0.009:
            audit("review.conflict", f"{txn_id}: merchant records show {tk(payment.amount)} and {tk(amount)}")
            result = "This ID already exists with another amount. Sent to review.", "warning"
        else:
            result = "Already recorded. The balance did not change.", "info"
    else:
        reused = any(proof.source == "buyer" for proof in payment.proofs)
        result = ((f"This proof shows {tk(amount)}, but the payment is {tk(payment.amount)}.", "danger")
                  if abs(payment.amount - amount) > 0.009 else
                  ("This transaction ID was already used.", "danger") if reused else
                  ("The screenshot was checked against your merchant record.", "info"))

    if not (cash and not data.get("text")):
        db.session.add(Proof(user_id=g.user.id, payment=payment, source=source, txn_id=txn_id, amount=amount,
                             provider=provider, sender=sender, text=(data.get("text") or "")[:5000],
                             reused=reused, at=now()))
    db.session.flush()
    if order:
        if payment.order_id and payment.order_id != order.id:
            raise BadInput(f"That transaction already belongs to {payment.order.code}.")
        if not payment.order_id:
            link_payment(payment, order, allow_over=allow_over)
    elif g.user.auto_match and not payment.order_id and not reused:
        order = use("f05_matching", "auto_match", lambda payment: None)(payment)      # F05 finds the order, when it is merged
        if order:
            result = f"{result[0]} Matched to {order.code} automatically.", result[1]
    return payment, *result


def confirm_payment(payment, txn_id, allow_over=False):
    """The owner looked in the wallet and the money is there. Only this, or a wallet record, makes a proof count.
    Returns the payment that counts: when the wallet record is already saved, the proof is joined to it."""
    if payment.direction != "in" or payment.source == "courier" or payment.status != "confirmed" or payment.verified:
        raise BadInput("This payment does not need confirming.")
    txn_id = (txn_id or payment.txn_id or "").strip().upper()
    if not txn_id:
        raise BadInput("Type the transaction ID from your wallet first.")
    check_payment(txn_id)
    other = q(Payment).filter(Payment.txn_key == txn_key(txn_id), Payment.id != payment.id, Payment.direction == "in",
                              Payment.status != "rejected").first()
    if other:
        return join_payment(payment, other)
    order = payment.order
    if order and payment.amount > order.due + 0.009 and not allow_over:
        raise BadInput(f"{tk(payment.amount)} is more than the {tk(order.due)} due on {order.code}. "
                       "Tick the overpayment box if this is correct.")
    payment.txn_id, payment.txn_key = txn_id, txn_key(txn_id)
    payment.verified, payment.note = True, "Confirmed by hand"
    audit("payment.confirm", f"{order.code + ' <- ' if order else ''}{txn_id} {tk(payment.amount)} confirmed by hand")
    db.session.flush()
    return payment


def join_payment(proof, record):
    """The same money was saved twice: a proof without its right ID, and the wallet record. Keep the wallet record."""
    if not record.verified:
        raise BadInput("Another proof has that transaction ID. Open it and reject one of the two.")
    if abs(record.amount - proof.amount) > 0.009:
        raise BadInput(f"Your wallet record with that ID shows {tk(record.amount)}, not {tk(proof.amount)}.")
    if record.order_id and proof.order_id and record.order_id != proof.order_id:
        raise BadInput(f"That transaction already belongs to {record.order.code}.")
    if proof.order_id and not record.order_id:
        order, proof.order = proof.order, None
        link_payment(record, order)
    for row in list(proof.proofs):
        row.payment = record
    proof.order, proof.status, proof.txn_key, proof.note = None, "rejected", "", f"Joined with {record.txn_id}"
    audit("payment.join", f"{proof.txn_id or 'No ID'} {tk(proof.amount)} joined with {record.txn_id}")
    db.session.flush()
    return record


def check_refunds(payment):
    """Stop when a refund on the order needs the money of this payment."""
    order = payment.order
    if not order or not payment.verified:
        return
    waiting = sum(p.amount for p in order.payments if p.direction == "out" and p.status == "pending")
    if order.received - payment.amount < order.refunded + waiting - 0.009:
        raise BadInput(f"{order.code} has a refund that needs this money. Dismiss it on the Cash page first." if waiting
                       else f"A refund was already paid on {order.code}.")


def link_payment(payment, order, automatic=False, allow_over=False):
    if payment.order_id or payment.direction != "in" or payment.status == "rejected":
        raise BadInput("This payment is no longer available for matching.")
    if not order.active or order.due <= 0:
        raise BadInput("Nothing is due on that order.")
    if payment.amount > order.due + 0.009 and not allow_over:
        raise BadInput(f"{tk(payment.amount)} is more than the {tk(order.due)} due. "
                       "Tick the overpayment box if this is correct.")
    payment.order = order
    audit("payment.match", f"{order.code} <- {payment.txn_id or 'No ID'} {tk(payment.amount)}"
                           + (" (automatic)" if automatic else ""))
    db.session.flush()
