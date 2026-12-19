from py4web import Field

from .common import db

# A table to store names.
db.define_table(
    "person",
    Field("name", "string"),
)

# Seed with sample names on first run (idempotent — only if the table is empty).
_SAMPLE_NAMES = [
    "Alice", "Bob", "Carol", "David", "Eve",
    "Frank", "Grace", "Heidi", "Ivan", "Judy",
    "Mallory", "Oscar", "Peggy", "Trent", "Walter",
]

if db(db.person).count() == 0:
    for name in _SAMPLE_NAMES:
        db.person.insert(name=name)
    db.commit()
