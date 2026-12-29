"""Helpers for the tests of every feature. conftest.py has already chosen a temporary database."""
import io
import json
from datetime import timedelta

import pytest

from app import app, db
from common import apis
from common.core import today
from common.models import Order, User
from common.loader import is_on


def needs(*features):
    """Skip a test until these features are merged too, so that the tests stay green while the project is put together."""
    missing = [name for name in features if not is_on(name)]
    return pytest.mark.skipif(bool(missing), reason="Waiting for " + ", ".join(missing))


def last(model, shop):
    db.session.expire_all()
    return model.query.filter_by(user_id=shop.uid).order_by(model.id.desc()).first()


def order(shop, qty=2, phone="01711111111", **more):
    shop.post("/orders/new", data=dict(act="save", name="Ayesha", phone=phone, product=shop.pid, qty=qty, **more))
    return last(Order, shop)


def pay(shop, txn, amount, source="merchant", sender="01711111111", provider="bKash", text="message"):
    return shop.post("/payments/save", follow_redirects=True, data=dict(
        source=source, txn_id=txn, amount=amount, provider=provider, sender=sender, paid_at="", text=text)).text


def status(shop, o, new, **form):
    shop.post(f"/orders/{o.id}/status", data=dict(status=new, **form))
    return last(Order, shop)


def deliver(shop, o, cod="700"):
    for new in ("confirmed", "packed"):
        status(shop, o, new)
    status(shop, o, "dispatched", courier="Pathao", cod=cod)
    return status(shop, o, "delivered")


class Reply:
    def __init__(self, data=None, code=200):
        self.data, self.status_code, self.ok, self.content = data, code, code < 400, b"x"

    def json(self):
        return self.data


def spend(shop, category, amount, kind="paid", **more):
    shop.post("/expenses", data=dict(kind=kind, category=category, amount=amount, **more))


def small_image():
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (60, 60), "white").save(out, "PNG")
    return out.getvalue()


def order_pay(shop, o, **form):
    data = dict(source="merchant", provider="bKash", txn_id="", amount="", sender="", paid_at="")
    return shop.post(f"/orders/{o.id}/payment", data=dict(data, **form), follow_redirects=True).text


def month_ago(day=10):
    return (today().replace(day=1) - timedelta(days=1)).replace(day=day)


def everything():
    """Every row of every table."""
    return {table.name: db.session.execute(table.select().order_by(*table.primary_key)).all() for table in db.metadata.sorted_tables}


def says(text):
    return {"type": "model_output", "content": [{"type": "text", "text": text}]}


@pytest.fixture
def gemini(monkeypatch):
    """gemini(reply, reply, ...) plays Gemini. Each reply is a list of steps, or a Reply. Returns what was sent to it."""
    def play(*replies):
        sent, left = [], list(replies)

        def request(method, url, **options):
            assert method == "POST" and url == "https://generativelanguage.googleapis.com/v1beta/interactions"
            sent.append(json.loads(json.dumps(options["json"])))
            reply = left.pop(0)
            return reply if isinstance(reply, Reply) else Reply({"status": "completed", "steps": reply})
        monkeypatch.setattr(apis.requests, "request", request)
        return sent
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    play()                                                                        # nothing may be sent unless a test says so
    return play


def figures_of(shop, rule, *args):
    from flask import g
    db.session.expire_all()
    with app.test_request_context():
        g.user = db.session.get(User, shop.uid)
        return rule(*args)
