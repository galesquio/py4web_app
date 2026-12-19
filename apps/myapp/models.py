from py4web import Field

from .common import db

# Define your tables here. `define_table` is idempotent: calling it again
# with the same name returns the existing table (safe across app reloads).
db.define_table(
    "task",
    Field("title", "string"),
    Field("done", "boolean", default=False),
)
