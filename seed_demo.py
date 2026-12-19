"""Seed the database with demo data.

Creates:
  * 1 admin user
  * 1 root member + 14 demo members across 4 binary levels (balanced tree)
  * sample beauty products
  * paid orders (so BV propagation, referral/retail commissions are populated)

Run from the project root:

    python seed_demo.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
os.environ.setdefault("PY4WEB_APPS_FOLDER", os.path.join(ROOT, "apps"))

# Load the app the same way py4web does (sets up DAL + imports all apps).
from py4web.core import install_args, Reloader

install_args(dict(apps_folder=os.path.join(ROOT, "apps"), yes=True))
Reloader.import_apps()

from apps.myapp.common import db, auth, grant_role  # noqa: E402
from apps.myapp.services.tree_service import place_member, generate_member_code  # noqa: E402
from apps.myapp.services import commission_service  # noqa: E402

PASSWORD = "password123"


def create_user(email, first, last, role=None):
    res = auth.register(
        dict(email=email, password=PASSWORD, first_name=first, last_name=last),
        send=False,
    )
    if res.get("errors"):
        raise RuntimeError("register failed for %s: %s" % (email, res["errors"]))
    user_id = res["id"]
    if role:
        grant_role(user_id, role)
    return user_id


def create_member(user_id, sponsor_id=None, leg=None):
    mid = db.member_profile.insert(
        user_id=user_id,
        member_code=generate_member_code(),
        spillover_pref="AUTO_WEAK",
    )
    db.commit()
    place_member(sponsor_id, mid, leg)
    return mid


def seed_products():
    products = [
        dict(sku="SK-START", name="Beauty Starter Kit", description="Intro bundle: cleanser, serum, moisturizer.", retail_price=149.0, member_price=99.0, bv=100.0, pv=100.0, stock_qty=500, is_starter_kit=True),
        dict(sku="SK-SERUM", name="Radiance Serum", description="Vitamin C brightening serum.", retail_price=79.0, member_price=49.0, bv=50.0, pv=50.0, stock_qty=800, is_starter_kit=False),
        dict(sku="SK-MOIST", name="Hydra Moisturizer", description="Deep-hydration cream.", retail_price=49.0, member_price=29.0, bv=30.0, pv=30.0, stock_qty=1000, is_starter_kit=False),
        dict(sku="SK-LIP", name="Velvet Lipstick Set", description="Set of 3 matte lipsticks.", retail_price=29.0, member_price=19.0, bv=20.0, pv=20.0, stock_qty=1200, is_starter_kit=False),
    ]
    for p in products:
        if not db(db.product.sku == p["sku"]).count():
            db.product.insert(**p)
    db.commit()


def create_paid_order(credited_member_id, items):
    """items: list of (product_id, qty). Creates a PAID order and processes it."""
    total_amount = 0.0
    total_bv = 0.0
    total_pv = 0.0
    lines = []
    for product_id, qty in items:
        product = db.product(product_id)
        price = product.member_price
        lines.append((product, qty, price))
        total_amount += price * qty
        total_bv += (product.bv or 0) * qty
        total_pv += (product.pv or 0) * qty

    order_id = db.orders.insert(
        order_no="SEED" + str(order_id) if False else "ORD" + os.urandom(5).hex().upper(),
        buyer_id=None,
        credited_member_id=credited_member_id,
        order_type="member_purchase",
        total_amount=round(total_amount, 2),
        total_bv=round(total_bv, 2),
        total_pv=round(total_pv, 2),
        status="PAID",
        payment_ref="PAY" + os.urandom(6).hex(),
        paid_at=None,
    )
    for product, qty, price in lines:
        db.order_item.insert(
            order_id=order_id,
            product_id=product.id,
            qty=qty,
            unit_price=price,
            unit_bv=product.bv,
            unit_pv=product.pv,
            line_total=round(price * qty, 2),
        )
    db.commit()
    commission_service.process_paid_order(order_id)
    return order_id


def seed():
    print("Seeding database...")

    # 1. admin
    create_user("admin@example.com", "Admin", "User", role="admin")
    print("  admin created")

    # 2. root member
    root_uid = create_user("root@example.com", "Root", "Member")
    root_mid = create_member(root_uid, None, None)
    print("  root member:", db.member_profile(root_mid).member_code)

    # 3. 14 members in a balanced binary tree (levels 1-3)
    counter = [0]
    parents = [root_mid]
    leaf_ids = []
    for level in range(3):
        next_parents = []
        for parent in parents:
            for leg in ("LEFT", "RIGHT"):
                counter[0] += 1
                n = counter[0]
                uid = create_user(
                    "member%d@example.com" % n, "Member", str(n)
                )
                mid = create_member(uid, parent, leg)
                next_parents.append(mid)
        if level == 2:
            leaf_ids = next_parents
        parents = next_parents
    print("  %d members created (total %d)" % (counter[0], counter[0] + 1))

    # 4. products
    seed_products()
    print("  products seeded")

    # 5. paid orders: each leaf member buys a starter kit -> BV propagates up
    starter = db(db.product.sku == "SK-START").select().first()
    for leaf in leaf_ids:
        create_paid_order(leaf, [(starter.id, 1)])
    print("  %d paid starter-kit orders processed" % len(leaf_ids))

    # 6. run the pairing cycle once so pairing + matching bonuses exist
    results = commission_service.run_daily_pairing_cycle(dry_run=False)
    paid = [r for r in results if r.get("bonus_amount")]
    print("  pairing cycle: %d members paid" % len(paid))

    total_members = db(db.member_profile).count()
    total_orders = db(db.orders).count()
    total_ledger = db(db.wallet_ledger).count()
    print("Done. members=%d orders=%d ledger_entries=%d" % (total_members, total_orders, total_ledger))
    print("Login as admin@example.com / %s (member accounts use the same password)." % PASSWORD)


if __name__ == "__main__":
    seed()
