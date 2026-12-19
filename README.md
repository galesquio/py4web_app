# Beauty Direct — py4web MLM Platform

A member-based direct-selling platform for beauty products, built on py4web,
with a **Hybrid Binary MLM compensation engine**. Compensation is **volume-based**
(commissions are earned on product *Business Volume*, not recruitment fees).

## What's here

- **Auth & roles** — `py4web.utils.auth.Auth` for authentication and
  `pydal.tools.tags.Tags` for role-based authorization (`admin`, `member`,
  `finance`). No web2py-style `auth_group` is used for roles.
- **Binary tree** — placement via `member_profile` + a `binary_closure` table
  for fast ancestor/subtree queries, with spillover (`AUTO_WEAK`,
  `EXTREME_LEFT`, `EXTREME_RIGHT`) and a unique slot constraint.
- **Commission engine** (`services/`) — direct referral, retail profit,
  unilevel repeat-purchase bonuses, a daily **binary pairing cycle** with
  per-rank caps and carry-forward flush, and **matching bonuses** up the
  sponsor chain. Every payout is idempotent (unique `idempotency_key`) and
  transactional (`db.commit()` / `db.rollback()`).
- **Wallet** — an append-only `wallet_ledger` with balances derived from the
  sum of entries, and a withdrawal workflow.
- **Member portal** — dashboard (balance, L/R BV meters, referral links),
  interactive genealogy (binary tree + sponsor lineage with search), store,
  orders, wallet, and withdrawals.
- **Admin console** — dashboard metrics, product CRUD, order status
  (triggers commissions/reversals), compensation config (DB-driven), pairing
  preview/execute, and withdrawal approval.

## Structure

```
apps/myapp/
  __init__.py        # app entry
  settings.py        # DB URI, session secret
  common.py          # db, session, cache, flash, auth, roles
  models.py          # all tables (member_profile, binary_closure, orders, ...)
  controllers.py     # routes (thin — logic lives in services/)
  services/
    tree_service.py       # placement, BV propagation, tree/lineage queries
    commission_service.py # order commissions, pairing cycle, reversals
    wallet_service.py     # balances, ledger entries, withdrawals
  templates/         # YATL templates (public, member, admin)
  static/            # CSS (constellation theme) + JS (genealogy)
seed_demo.py         # demo data seeder
tests/               # pytest suite
```

## Run locally

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows  (source .venv/bin/activate on macOS/Linux)
pip install py4web
py4web run apps
```

Open http://127.0.0.1:8000/myapp

## Seed demo data

```bash
python seed_demo.py
```

Creates 1 admin, 1 root member + 14 members (4 binary levels), beauty
products, and paid orders, then runs one pairing cycle.

Login: `admin@example.com` / `password123` (admin), or
`root@example.com` / `password123` (root member). All demo members share the
same password.

## Run tests

```bash
pip install pytest
python -m pytest tests -q
```

The suite covers spillover placement, L/R BV propagation, pairing cap +
flush-out, matching bonuses, sponsor lineage, and double-payout idempotency.

## Deploy to PythonAnywhere

Same flow as any py4web app (see below): create a **Manual configuration** web
app, `git clone` this repo, make a virtualenv (`mkvirtualenv --python=python3.12`),
`pip install py4web`, and point the WSGI file at `apps/`:

```python
import sys, os
path = "/home/<you>/py4web_app"
if path not in sys.path:
    sys.path.insert(0, path)
os.environ["PY4WEB_DASHBOARD_MODE"] = "full"          # optional admin dashboard
os.environ["PY4WEB_PASSWORD_FILE"] = path + "/password.txt"
from py4web.core import wsgi
application = wsgi(apps_folder=path + "/apps")
```

Then `python seed_demo.py` once to populate the demo data, and Reload.

## Admin dashboard (web2py "admin" equivalent)

The `_dashboard` app (at `/_dashboard`) provides error tickets, an in-browser
file editor, and database admin (`/_dashboard/dbadmin/myapp/db/<table>`). It is
disabled by default — see `README`'s dashboard section or `wsgi.py` for the
env vars to enable it, and set a password with `py4web set_password`.

## Database

SQLite for local dev (`apps/myapp/databases/storage.db`). For PostgreSQL, set
`MYAPP_DB_URI` (e.g. `postgres://user:pass@host/db`) — the schema is portable.

## Compensation plan (defaults, all DB-driven)

- **Direct referral**: `direct_referral_bv_pct`% of starter-kit BV to the sponsor.
- **Pairing**: `min(left_bv, right_bv)` matched into `pairing_bv_unit`-sized
  pairs, paying `pairing_bonus_per_unit` each, capped daily by rank
  (`daily_pair_cap_by_rank`) with carry-forward capped at `max_carry_bv`.
- **Matching bonus**: `matching_bonus_pcts_json` (e.g. `[10, 5, 3]`) paid up the
  sponsor chain on each pairing bonus.
- **Unilevel**: `unilevel_pcts_json` (e.g. `[5, 3, 2]`) on repeat purchases.
- **Active status**: `min_monthly_pv_active` personal volume extends `active_until`.

Edit these in the admin console at `/myapp/admin/config` — no code changes needed.
