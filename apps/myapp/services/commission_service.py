"""Commission engine: order commissions, the daily binary pairing cycle,
matching bonuses, and reversals.

Every write is wrapped in a transaction (``db.commit()``/``db.rollback()``)
and guarded by unique ``idempotency_key`` values so a retried run never pays
twice.
"""
import datetime

from ..common import db
from .wallet_service import record_entry, round2
from .tree_service import propagate_bv


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def get_config():
    """Return the active compensation_config row (creating a default if none)."""
    row = db(db.compensation_config).select().first()
    if row is None:
        row_id = db.compensation_config.insert()
        db.commit()
        row = db.compensation_config(row_id)
    return row


def _sponsor_chain(member_id, generations):
    """Return up to ``generations`` sponsor member ids (nearest first)."""
    chain = []
    cur = db.member_profile(member_id)
    for _ in range(generations):
        if cur is None or cur.sponsor_id is None:
            break
        sponsor = db.member_profile(cur.sponsor_id)
        if sponsor is None:
            break
        chain.append(sponsor.id)
        cur = sponsor
    return chain


# ---------------------------------------------------------------------------
# Order processing
# ---------------------------------------------------------------------------
def process_paid_order(order_id):
    """Idempotently award commissions when an order becomes PAID."""
    order = db.orders(order_id)
    if order is None or order.status != "PAID":
        return {"status": "skipped", "reason": "not paid"}

    config = get_config()
    idem = f"order_paid:{order.id}"
    if db(db.wallet_ledger.idempotency_key == idem).select(db.wallet_ledger.id).first():
        return {"status": "already_processed"}

    credited = db.member_profile(order.credited_member_id)
    if credited is None:
        return {"status": "skipped", "reason": "no credited member"}

    try:
        # 1. Propagate BV up the binary tree (core volume mechanism).
        propagate_bv(credited.id, order.total_bv, order.id)

        # Split the order into starter-kit vs repeat-purchase BV.
        items = db(db.order_item.order_id == order.id).select()
        starter_bv = 0.0
        repeat_bv = 0.0
        for it in items:
            product = db.product(it.product_id)
            item_bv = (it.unit_bv or 0) * (it.qty or 1)
            if product and product.is_starter_kit:
                starter_bv += item_bv
            else:
                repeat_bv += item_bv

        # 2. Retail profit (retail orders only): retail - member price margin.
        if order.order_type == "retail_order":
            profit = 0.0
            for it in items:
                product = db.product(it.product_id)
                if product:
                    profit += ((it.unit_price or 0) - (product.member_price or 0)) * (it.qty or 1)
            if profit > 0:
                record_entry(
                    credited.id, "RETAIL_PROFIT", profit,
                    reference_type="order", reference_id=order.id,
                    idempotency_key=f"{idem}:retail",
                    description=f"Retail profit on {order.order_no}",
                )

        # 3. Direct referral bonus on starter kits -> sponsor.
        if starter_bv > 0:
            sponsor = db.member_profile(credited.sponsor_id) if credited.sponsor_id else None
            if sponsor:
                pct = config.direct_referral_bv_pct or 0
                amount = starter_bv * pct / 100.0
                if amount > 0:
                    record_entry(
                        sponsor.id, "DIRECT_REFERRAL", amount,
                        reference_type="order", reference_id=order.id,
                        idempotency_key=f"{idem}:referral",
                        description=f"Direct referral on {order.order_no}",
                    )

        # 4. Unilevel repeat-purchase bonus up the sponsor chain.
        if repeat_bv > 0:
            pcts = config.unilevel_pcts_json or []
            chain = _sponsor_chain(credited.id, len(pcts))
            for idx, sponsor_id in enumerate(chain):
                pct = pcts[idx] if idx < len(pcts) else 0
                if not pct:
                    continue
                amount = repeat_bv * pct / 100.0
                record_entry(
                    sponsor_id, "UNILEVEL_BONUS", amount,
                    reference_type="order", reference_id=order.id,
                    idempotency_key=f"{idem}:unilevel:{idx}",
                    description=f"Unilevel gen {idx + 1} on {order.order_no}",
                )

        # 5. Active status: monthly PV threshold extends active_until.
        if (order.total_pv or 0) >= (config.min_monthly_pv_active or 0):
            new_until = datetime.date.today() + datetime.timedelta(days=30)
            credited.update_record(is_active=True, active_until=new_until)

        # Mark processed (the idempotency key above already prevents re-runs,
        # but keep a sentinel so reverse logic can find the order's entries).
        record_entry(
            credited.id, "ORDER_PAYMENT", 0.0,
            reference_type="order", reference_id=order.id,
            idempotency_key=idem,
            description=f"Order {order.order_no} processed",
        )

        db.commit()
        return {"status": "processed"}
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Daily pairing cycle
# ---------------------------------------------------------------------------
def run_daily_pairing_cycle(cycle_date=None, dry_run=False):
    """Run the binary pairing cycle for all eligible members.

    Returns a list of result dicts (also used by the dry-run preview).
    """
    cycle_date = cycle_date or datetime.date.today()
    config = get_config()
    unit = config.pairing_bv_unit or 100
    bonus_per_unit = config.pairing_bonus_per_unit or 10
    max_carry = config.max_carry_bv or 0
    caps = config.daily_pair_cap_by_rank or {}
    matching_pcts = config.matching_bonus_pcts_json or []

    members = db(db.member_profile.is_active == True).select()  # noqa: E712
    results = []

    for member in members:
        left_in = member.left_bv or 0
        right_in = member.right_bv or 0
        if left_in <= 0 or right_in <= 0:
            continue  # nothing to pair

        matched = min(left_in, right_in)
        pairs = int(matched // unit)
        cap = caps.get(member.rank) if isinstance(caps, dict) else caps
        pairs_paid = min(pairs, cap) if cap is not None else pairs
        pairs_capped = pairs - pairs_paid

        consumed = pairs_paid * unit
        bonus = pairs_paid * bonus_per_unit

        left_remaining = left_in - consumed
        right_remaining = right_in - consumed
        left_carry = min(left_remaining, max_carry) if max_carry else left_remaining
        right_carry = min(right_remaining, max_carry) if max_carry else right_remaining
        left_flushed = max(0.0, left_remaining - left_carry)
        right_flushed = max(0.0, right_remaining - right_carry)
        bv_flushed = left_flushed + right_flushed

        result = {
            "member_id": member.id,
            "member_code": member.member_code,
            "left_bv_in": left_in,
            "right_bv_in": right_in,
            "matched_bv": matched,
            "pairs_paid": pairs_paid,
            "pairs_capped": pairs_capped,
            "bv_flushed": bv_flushed,
            "bonus_amount": round2(bonus),
            "matching": [],
        }

        if dry_run:
            results.append(result)
            continue

        idem = f"pairing:{cycle_date.isoformat()}:{member.id}"
        if db(db.wallet_ledger.idempotency_key == idem).select(db.wallet_ledger.id).first():
            results.append({"member_id": member.id, "skipped": "already_run"})
            continue

        try:
            member.update_record(
                left_bv=round2(left_carry),
                right_bv=round2(right_carry),
                left_carry_bv=round2(left_carry),
                right_carry_bv=round2(right_carry),
            )

            if bonus > 0:
                record_entry(
                    member.id, "BINARY_PAIRING", bonus,
                    reference_type="pairing", reference_id=member.id,
                    idempotency_key=idem,
                    description=f"Binary pairing {cycle_date.isoformat()}",
                )
                # Matching bonus up the sponsor tree.
                chain = _sponsor_chain(member.id, len(matching_pcts))
                for idx, sponsor_id in enumerate(chain):
                    pct = matching_pcts[idx] if idx < len(matching_pcts) else 0
                    if not pct:
                        continue
                    m_amount = bonus * pct / 100.0
                    record_entry(
                        sponsor_id, "MATCHING_BONUS", m_amount,
                        reference_type="pairing", reference_id=member.id,
                        idempotency_key=f"{idem}:matching:{idx}",
                        description=f"Matching bonus gen {idx + 1}",
                    )
                    result["matching"].append(
                        {"sponsor_id": sponsor_id, "amount": round2(m_amount)}
                    )

            db.pairing_cycle_log.insert(
                member_id=member.id,
                cycle_date=cycle_date,
                left_bv_in=left_in,
                right_bv_in=right_in,
                matched_bv=matched,
                pairs_paid=pairs_paid,
                pairs_capped=pairs_capped,
                bv_flushed=round2(bv_flushed),
                bonus_amount=round2(bonus),
            )
            db.commit()
            results.append(result)
        except Exception:
            db.rollback()
            raise

    return results


# ---------------------------------------------------------------------------
# Reversals
# ---------------------------------------------------------------------------
def reverse_order_commissions(order_id):
    """Insert offsetting REVERSAL rows for every entry tied to an order."""
    order = db.orders(order_id)
    if order is None:
        return {"status": "not_found"}

    idem = f"order_reversal:{order.id}"
    if db(db.wallet_ledger.idempotency_key == idem).select(db.wallet_ledger.id).first():
        return {"status": "already_reversed"}

    entries = db(
        (db.wallet_ledger.reference_type == "order")
        & (db.wallet_ledger.reference_id == order.id)
        & (db.wallet_ledger.amount > 0)
    ).select()

    try:
        for e in entries:
            record_entry(
                e.member_id, "REVERSAL", -e.amount,
                reference_type="order_reversal", reference_id=order.id,
                idempotency_key=f"{idem}:{e.id}",
                description=f"Reversal of {e.entry_type} for {order.order_no}",
            )
        db.commit()
        return {"status": "reversed", "entries": len(entries)}
    except Exception:
        db.rollback()
        raise
