import datetime

from py4web import action, request, redirect, URL

from .common import db, session, flash


@action("index", method=["GET"])
@action.uses("index.html", session)
def index():
    return dict(title="Home", message="Hello from py4web!")


@action("api/ping", method=["GET"])
@action.uses(session)
def ping():
    return dict(status="ok", time=datetime.datetime.utcnow().isoformat() + "Z")


@action("tasks", method=["GET", "POST"])
@action.uses("tasks.html", db, session, flash)
def tasks():
    if request.method == "POST":
        title = (request.params.get("title") or "").strip()
        if title:
            db.task.insert(title=title)
            flash.set("Task added")
            redirect(URL("tasks"))
    rows = db(db.task).select(orderby=~db.task.id)
    return dict(title="Tasks", tasks=rows)
