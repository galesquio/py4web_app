"""Pytest setup: load the app against an isolated test SQLite DB and wipe it
before each test."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Isolated test DB (a separate sqlite file in the app's databases folder).
os.environ["MYAPP_DB_URI"] = "sqlite://test_storage.db"
os.environ["PY4WEB_APPS_FOLDER"] = os.path.join(ROOT, "apps")

_db_folder = os.path.join(ROOT, "apps", "myapp", "databases")
os.makedirs(_db_folder, exist_ok=True)
for _f in os.listdir(_db_folder):
    if "test_storage" in _f:
        os.remove(os.path.join(_db_folder, _f))

from py4web.core import install_args, Reloader  # noqa: E402

install_args(dict(apps_folder=os.path.join(ROOT, "apps"), yes=True))
Reloader.import_apps()

from apps.myapp.common import db, auth, grant_role  # noqa: E402,F401
from apps.myapp.services import tree_service, commission_service, wallet_service  # noqa: E402,F401
from apps.myapp.services.tree_service import (  # noqa: E402
    place_member, generate_member_code, get_sponsor_lineage,
)

_ALL_TABLES = [
    "binary_closure", "order_item", "wallet_ledger", "pairing_cycle_log",
    "orders", "product", "compensation_config", "withdrawal_request",
    "audit_log", "auth_user_tag_role", "member_profile", "auth_membership",
    "auth_group", "auth_event", "auth_credentials", "auth_attempt", "auth_user",
]


def make_member(email, first="First", last="Last", sponsor_id=None, leg=None):
    """Create an auth_user + member_profile, place it, return the profile row."""
    res = auth.register(
        dict(email=email, password="password123", first_name=first, last_name=last),
        send=False,
    )
    assert not res.get("errors"), res.get("errors")
    mid = db.member_profile.insert(
        user_id=res["id"],
        member_code=generate_member_code(),
        spillover_pref="AUTO_WEAK",
    )
    db.commit()
    place_member(sponsor_id, mid, leg)
    return db.member_profile(mid)


@pytest.fixture(autouse=True)
def reset_db():
    """Wipe all tables before each test for isolation."""
    for table in _ALL_TABLES:
        try:
            db(db[table]).delete()
        except Exception:
            pass
    db.commit()
    yield


@pytest.fixture
def make():
    return make_member
