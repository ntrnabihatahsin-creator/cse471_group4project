"""Switches on every feature that is in the project, so the site also works while some are not merged yet."""
from functools import lru_cache
from importlib import import_module
from pathlib import Path

from jinja2 import ChoiceLoader, FileSystemLoader

from common.core import app

ROOT = Path(__file__).resolve().parent.parent
FEATURES = {
    "f01_orders": ("module1", "Orders and customers"), "f02_payments": ("module1", "Payment inbox"),
    "f03_inventory": ("module1", "Inventory"),
    "f04_fulfilment": ("module2", "Fulfilment"), "f05_matching": ("module2", "Payment matching"),
    "f06_suppliers": ("module2", "Suppliers and purchases"),
    "f07_collections": ("module3", "Collections and dues"), "f08_profit": ("module3", "Profit and pricing"),
    "f09_cash": ("module3", "Cash and courier"), "f10_today": ("module3", "Home, Today list and alerts"),
    "f11_expenses": ("module3", "Expenses and VAT"), "f12_reports": ("module3", "Reports"),
}
# Shared pages that show the work of several features. Each starts when all of those are merged.
SHARED = {
    "demo": ("f01_orders", "f02_payments", "f03_inventory", "f04_fulfilment", "f05_matching"),
    "api": ("f01_orders", "f02_payments", "f10_today", "f12_reports"),
    "tasks": ("f10_today", "f11_expenses", "f12_reports"),
    "assistant": ("f03_inventory", "f05_matching", "f07_collections", "f09_cash", "f11_expenses", "f12_reports"),
}


@lru_cache(maxsize=None)
def is_on(name):
    """True when this part is in the project, together with every part it needs."""
    if name in SHARED:
        return all(is_on(other) for other in SHARED[name])
    module = FEATURES[name][0]
    if not (ROOT / module / name / "pages.py").exists():
        return False
    return all(is_on(other) for other in import_module(f"{module}.{name}").NEEDS)


def waits_for(name):
    """The features that this one needs and that are not on yet: ["F01"]. Empty when its own folder is not there."""
    module = FEATURES[name][0]
    if not (ROOT / module / name / "pages.py").exists():
        return []
    return [other[:3].upper() for other in import_module(f"{module}.{name}").NEEDS if not is_on(other)]


def use(name, rule, otherwise):
    """A rule of another feature, or `otherwise` while that feature is not merged yet."""
    return getattr(import_module(f"{FEATURES[name][0]}.{name}.rules"), rule) if is_on(name) else otherwise


@app.template_global()
def has(page):
    """Is this page in the project? The menu shows only pages that are."""
    return page in app.view_functions


def page_not_merged(error, endpoint, values):
    """A link to a page that is not merged yet opens a short explanation. With all 12 features, a wrong link is an error again."""
    if all(is_on(name) for name in FEATURES):
        return None
    return app.url_for("not_added")


def load():
    """Importing a pages.py registers its pages. Each feature keeps its page designs in its own templates folder."""
    on = [name for name in FEATURES if is_on(name)]
    folders = [ROOT / FEATURES[name][0] / name / "templates" for name in on]
    app.jinja_loader = ChoiceLoader([FileSystemLoader(ROOT / "common" / "templates"), *(FileSystemLoader(folder) for folder in folders)])
    app.url_build_error_handlers.append(page_not_merged)
    for page in ("auth", "settings", "home"):
        import_module(f"common.{page}")
    for name in on:
        import_module(f"{FEATURES[name][0]}.{name}.pages")
    for name in SHARED:
        if is_on(name):
            import_module(f"common.{name}")
