"""Starts ReconcileX.

Local:   python app.py            -> http://127.0.0.1:5000
Online:  gunicorn app:app         (see Dockerfile)
"""
import os

from common import loader, models    # noqa: F401  models registers the tables
from common.core import add_missing_columns, app, db

loader.load()                        # the shared pages, and every feature that is in the project

from common import auth              # noqa: E402

with app.app_context():
    db.create_all()                  # makes any missing table, never deletes one
    add_missing_columns()            # and any missing column
    loader.use("f11_expenses", "keep_old_vat_rates", lambda: None)()
    auth.ensure_admin()
    if os.environ.get("DEMO_SHOP") == "1" and loader.is_on("demo"):
        from common import demo
        demo.ensure_demo()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5000)
