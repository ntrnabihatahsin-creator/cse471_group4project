"""Small shared pages: the health check, and what to show while some features are not merged yet."""
from flask import render_template

from common.core import app, owner
from common.loader import FEATURES, is_on, waits_for


@app.route("/healthz")
def healthz():
    return "ok"


@app.route("/not-added", methods=["GET", "POST"])
@owner
def not_added():
    """Links to a feature that is not merged yet lead here."""
    return render_template("not_added.html", title="This part is not added yet", features=progress())


def progress():
    """[(F01, its title, what to show beside it)]"""
    rows = []
    for name, (_, title) in FEATURES.items():
        waiting = waits_for(name)
        state = "Ready" if is_on(name) else "Waiting for " + ", ".join(waiting) if waiting else "Not added yet"
        rows.append((name[:3].upper(), title, state))
    return rows


if not is_on("f10_today"):                                         # F10 brings the real Home page
    @app.route("/dashboard")
    @owner
    def dashboard():
        return render_template("not_added.html", title="Home", features=progress())
