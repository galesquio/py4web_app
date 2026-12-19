"""Tests for the Hybrid Binary MLM services: placement, BV propagation,
pairing, matching bonuses, lineage, and idempotency."""
from apps.myapp.common import db
from apps.myapp.services.tree_service import get_sponsor_lineage, propagate_bv
from apps.myapp.services.commission_service import (
    get_config, run_daily_pairing_cycle, process_paid_order,
)
from apps.myapp.services.wallet_service import get_balance, record_entry


def _set_config(**kw):
    config = get_config()
    db(db.compensation_config.id == config.id).update(**kw)
    db.commit()


def _set_bv(member, left, right):
    member.update_record(left_bv=left, right_bv=right)
    db.commit()


# ---------------------------------------------------------------------------
def test_spillover_placement(make):
    root = make("root@t.com", sponsor_id=None)
    b = make("b@t.com", sponsor_id=root.id, leg="LEFT")
    # A's left is now occupied by B; a new LEFT placement must spill over.
    c = make("c@t.com", sponsor_id=root.id, leg="LEFT")

    # C is personally sponsored by root, but placed under B on B's left.
    assert c.sponsor_id == root.id
    assert c.placement_parent_id == b.id
    assert c.leg_position == "LEFT"

    # No two members can share a slot: root's left still holds B.
    left_child = db(
        (db.member_profile.placement_parent_id == root.id)
        & (db.member_profile.leg_position == "LEFT")
    ).select().first()
    assert left_child.id == b.id


def test_bv_propagation(make):
    root = make("root@t.com", sponsor_id=None)
    left = make("left@t.com", sponsor_id=root.id, leg="LEFT")
    right = make("right@t.com", sponsor_id=root.id, leg="RIGHT")

    propagate_bv(left.id, 100)
    propagate_bv(right.id, 100)

    root = db.member_profile(root.id)
    assert root.left_bv == 100
    assert root.right_bv == 100


def test_pairing_cap_and_flush(make):
    _set_config(
        pairing_bv_unit=100, pairing_bonus_per_unit=10,
        max_carry_bv=200, daily_pair_cap_by_rank={"STARTER": 1},
    )
    root = make("root@t.com", sponsor_id=None)
    _set_bv(root, 500, 500)

    results = run_daily_pairing_cycle(dry_run=False)
    assert len(results) == 1
    r = results[0]
    assert r["pairs_paid"] == 1          # capped by rank cap
    assert r["pairs_capped"] == 4
    assert r["bonus_amount"] == 10.0

    root = db.member_profile(root.id)
    # 500 - (1 pair * 100) = 400, then flushed down to max_carry_bv = 200.
    assert root.left_bv == 200
    assert root.right_bv == 200
    assert r["bv_flushed"] == 400.0


def test_matching_bonus(make):
    _set_config(
        pairing_bv_unit=100, pairing_bonus_per_unit=10,
        max_carry_bv=0, daily_pair_cap_by_rank={},
        matching_bonus_pcts_json=[10, 5, 3],
    )
    sponsor = make("sponsor@t.com", sponsor_id=None)
    child = make("child@t.com", sponsor_id=sponsor.id, leg="LEFT")
    _set_bv(child, 100, 100)

    run_daily_pairing_cycle(dry_run=False)

    # sponsor earns a matching bonus = 10% of the child's pairing bonus (10).
    matching = db(
        (db.wallet_ledger.member_id == sponsor.id)
        & (db.wallet_ledger.entry_type == "MATCHING_BONUS")
    ).select()
    assert len(matching) == 1
    assert matching.first().amount == 1.0


def test_sponsor_lineage(make):
    root = make("root@t.com", sponsor_id=None)
    b = make("b@t.com", sponsor_id=root.id)
    c = make("c@t.com", sponsor_id=root.id)
    d = make("d@t.com", sponsor_id=b.id)

    gens = get_sponsor_lineage(root.id, max_depth=5)
    gen1 = {m["id"] for m in gens[0]}
    gen2 = {m["id"] for m in gens[1]}
    assert gen1 == {b.id, c.id}
    assert gen2 == {d.id}


def test_double_payout_idempotency(make):
    member = make("m@t.com", sponsor_id=None)
    # Same idempotency key must only ever create one ledger row.
    first = record_entry(member.id, "BINARY_PAIRING", 10.0, idempotency_key="idem:1")
    second = record_entry(member.id, "BINARY_PAIRING", 10.0, idempotency_key="idem:1")
    assert first is not None
    assert second is None
    assert get_balance(member.id) == 10.0


def test_order_commission_idempotency(make):
    _set_config(direct_referral_bv_pct=10)
    root = make("root@t.com", sponsor_id=None)
    member = make("buyer@t.com", sponsor_id=root.id, leg="LEFT")

    product_id = db.product.insert(
        sku="SK-TEST", name="Starter", retail_price=149, member_price=99,
        bv=100, pv=100, stock_qty=10, is_starter_kit=True,
    )
    order_id = db.orders.insert(
        order_no="ORD1", credited_member_id=member.id, order_type="member_purchase",
        total_amount=99, total_bv=100, total_pv=100, status="PAID", payment_ref="PAY1",
    )
    db.order_item.insert(order_id=order_id, product_id=product_id, qty=1, unit_price=99, unit_bv=100, unit_pv=100, line_total=99)
    db.commit()

    first = process_paid_order(order_id)
    second = process_paid_order(order_id)
    assert first["status"] == "processed"
    assert second["status"] == "already_processed"

    # sponsor got exactly one DIRECT_REFERRAL entry (10% of 100 BV = 10).
    referrals = db(
        (db.wallet_ledger.member_id == root.id)
        & (db.wallet_ledger.entry_type == "DIRECT_REFERRAL")
    ).select()
    assert len(referrals) == 1
    assert referrals.first().amount == 10.0
