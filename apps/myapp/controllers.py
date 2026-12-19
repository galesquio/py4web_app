import datetime
import random

from py4web import action, request, redirect, URL

from .common import db, session, flash


def _random_name():
    """Return a random name from the database, or a fallback if empty."""
    rows = db(db.person).select()
    return random.choice(rows).name if rows else "there"


@action("index", method=["GET"])
@action.uses("index.html", db, session)
def index():
    return dict(title="Home", name=_random_name())


@action("api/ping", method=["GET"])
@action.uses(session)
def ping():
    return dict(status="ok", time=datetime.datetime.utcnow().isoformat() + "Z")


@action("names", method=["GET", "POST"])
@action.uses("names.html", db, session, flash)
def names():
    if request.method == "POST":
        name = (request.params.get("name") or "").strip()
        if name:
            db.person.insert(name=name)
            flash.set("Name added")
            redirect(URL("names"))
    rows = db(db.person).select(orderby=~db.person.id)
    return dict(title="Names", people=rows)
