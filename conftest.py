"""pytest reads this file first. Run all tests with:  python -m pytest

Each test makes a new shop in a temporary database, so your real data is never touched.
"""
import os
import tempfile

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
os.environ.update(SECRET_KEY="test", TASK_KEY="task", DEMO_SHOP="", HTTPS="",
                  OCRSPACE_API_KEY="", GOOGLE_VISION_KEY="", BREVO_API_KEY="", BREVO_SENDER="",
                  GOOGLE_SERVICE_ACCOUNT="", ADMIN_EMAIL="", ADMIN_PASSWORD="")                           # tests never use a real service, even with keys in .env
os.environ["GEMINI_API_KEY"] = ""       # tests never ask the real Gemini

import pytest

from app import app, db
from common.loader import is_on
from common.models import Product, User
from common.testing import gemini       # noqa: F401  a fixture that several test files use

app.config["WTF_CSRF_ENABLED"] = False
number = 0


@pytest.fixture
def shop():
    """A signed-in client with one product: price 500, cost 300, stock 10."""
    global number
    number += 1
    client = app.test_client()
    client.post("/register", data=dict(shop="Test", email=f"t{number}@test.example", password="password1"))
    client.get("/settings")                                          # the first page of the day saves "last seen"
    if is_on("f03_inventory"):
        client.post("/inventory", data=dict(sku="A1", name="Red Kurti", cost="300", price="500", stock="10", low="3"))
    with app.app_context():
        client.uid = User.query.order_by(User.id.desc()).first().id
        if not is_on("f03_inventory"):
            db.session.add(Product(user_id=client.uid, sku="A1", name="Red Kurti", cost=300, price=500, stock=10, low=3))
            db.session.commit()
        client.pid = Product.query.filter_by(user_id=client.uid).first().id
        yield client
