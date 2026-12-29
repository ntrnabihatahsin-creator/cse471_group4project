"""F07 Collections and customer dues, grouped by deadline, with a reminder to copy."""
from urllib.parse import quote

from flask import flash, redirect, render_template, request, session, url_for

from common.core import app, audit, BadInput, day, db, dt, f, mine, owner, q, tk, today, whole
from common.models import Audit, Order
from module1.f01_orders.rules import change_promise
from module3.f07_collections.rules import group_for, GROUPS


LANGUAGES = {"both": "বাংলা + English", "bn": "বাংলা", "en": "English"}      # the first one is used until the owner chooses


def chosen_language():
    return session["lang"] if session.get("lang") in LANGUAGES else "both"


def reminder(order, amount, due_on, language):
    """The message for the customer of this order. "both" puts Bangla first and English under it."""
    if language == "both":
        return reminder(order, amount, due_on, "bn") + "\n\n" + reminder(order, amount, due_on, "en")
    if due_on < today():                                           # "pay by" a day that has passed makes no sense
        if language == "bn":
            return (f"প্রিয় {order.customer.name}, আপনার অর্ডার {order.code} এর {tk(amount)} বাকি আছে, যা {due_on:%d/%m/%Y} তারিখে "
                    f"দেওয়ার কথা ছিল। অনুগ্রহ করে দ্রুত পরিশোধ করবেন। ধন্যবাদ!")
        return (f"Hi {order.customer.name}, a friendly reminder: {tk(amount)} for order {order.code} was due on {dt(due_on)}. "
                f"Please pay as soon as you can. Thank you!")
    if language == "bn":
        return (f"প্রিয় {order.customer.name}, আপনার অর্ডার {order.code} এর {tk(amount)} বাকি আছে। "
                f"অনুগ্রহ করে {due_on:%d/%m/%Y} তারিখের মধ্যে পরিশোধ করবেন। ধন্যবাদ!")
    return (f"Hi {order.customer.name}, a friendly reminder: {tk(amount)} is due for order {order.code}. "
            f"Please pay by {dt(due_on)}. Thank you!")


@app.route("/collections")
@owner
def collections():
    if request.args.get("lang") in LANGUAGES:
        session["lang"] = request.args["lang"]
    language, groups = chosen_language(), {name: [] for name in GROUPS}
    for order in q(Order):
        for number, (due_on, amount) in enumerate(order.schedule):
            late = (today() - due_on).days
            groups[group_for(late)].append(dict(order=order, part=number, due_on=due_on, amount=amount, late=late,
                                                text=reminder(order, amount, due_on, language)))
    for rows in groups.values():
        rows.sort(key=lambda r: r["due_on"])
    moved = {}                                                     # how often each order's promised date was changed
    for change in q(Audit).filter_by(action="order.promise"):
        code = change.detail.split(" ")[0]
        moved[code] = moved.get(code, 0) + 1
    everything = [row for rows in groups.values() for row in rows]
    totals = dict(all=sum(r["amount"] for r in everything), late=sum(r["amount"] for r in everything if r["late"] > 0),
                  week=sum(r["amount"] for r in everything if -7 <= r["late"] <= 0))
    return render_template("collections.html", groups=groups, language=language, languages=LANGUAGES, moved=moved, totals=totals)


@app.route("/orders/<int:id>/remind", methods=["POST"])
@owner
def remind(id):
    """Remember the reminder. For WhatsApp, open the chat with the text ready: the owner still presses Send."""
    order, part = mine(Order, id), whole("part", blank=0)
    if part >= len(order.schedule):
        raise BadInput("Nothing is due on that order any more.")
    if order.reminded_on != today():
        order.reminded_on, order.reminders = today(), (order.reminders or 0) + 1
        audit("order.remind", f"{order.code} reminder prepared")
    db.session.commit()
    if f("how") != "whatsapp":
        return "", 204
    due_on, amount = order.schedule[part]
    text = reminder(order, amount, due_on, chosen_language())
    return redirect(f"https://wa.me/88{order.customer.phone}?text={quote(text)}")


@app.route("/orders/<int:id>/promise", methods=["POST"])
@owner
def promise(id):
    order, new = mine(Order, id), day("promised")
    if not new or new < today():
        raise BadInput("Choose today or a later date.")
    change_promise(order, new)
    db.session.commit()
    flash(f"{order.code} is now promised for {dt(new)}.", "success")
    return redirect(url_for("collections"))
