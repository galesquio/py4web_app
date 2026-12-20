import datetime

from py4web import Field

from .common import db


def _now():
    return datetime.datetime.utcnow()


# ---------------------------------------------------------------------------
# Enumerations (kept as plain string constants for portability)
# ---------------------------------------------------------------------------
RANKS = ("STARTER", "SILVER", "GOLD", "PLATINUM")
LEGS = ("LEFT", "RIGHT")
SPILLOVER_PREFS = ("AUTO_WEAK", "EXTREME_LEFT", "EXTREME_RIGHT")
ORDER_TYPES = ("member_purchase", "retail_order")
ORDER_STATUSES = ("PENDING", "PAID", "FULFILLED", "REFUNDED", "RETURNED")
LEDGER_ENTRY_TYPES = (
    "DIRECT_REFERRAL",
    "BINARY_PAIRING",
    "MATCHING_BONUS",
    "UNILEVEL_BONUS",
    "RETAIL_PROFIT",
    "ORDER_PAYMENT",
    "WITHDRAWAL",
    "REVERSAL",
)
WITHDRAWAL_STATUSES = ("PENDING", "APPROVED", "PAID", "REJECTED")


# ---------------------------------------------------------------------------
# 1. member_profile — extends auth_user (created by Auth in common.py)
# ---------------------------------------------------------------------------
db.define_table(
    "member_profile",
    Field("user_id", "reference auth_user", unique=True, ondelete="CASCADE"),
    Field("member_code", "string", unique=True),
    Field("sponsor_id", "reference member_profile", default=None),  # recruiter
    Field("placement_parent_id", "reference member_profile", default=None),  # binary upline
    Field("leg_position", "string", default=None),  # 'LEFT' | 'RIGHT' | None (root)
    Field("rank", "string", default="STARTER"),
    Field("is_active", "boolean", default=True),
    Field("active_until", "date", default=None),
    Field("left_bv", "double", default=0),
    Field("right_bv", "double", default=0),
    Field("left_carry_bv", "double", default=0),
    Field("right_carry_bv", "double", default=0),
    Field("spillover_pref", "string", default="AUTO_WEAK"),
    Field("created_on", "datetime", default=_now),
)

# Composite uniqueness: no two members can occupy the same binary slot.
# (Enforced in application code too; this index is a DB-level backstop.)
try:
    db.executesql(
        "CREATE UNIQUE INDEX IF NOT EXISTS member_profile_slot_unique "
        "ON member_profile(placement_parent_id, leg_position) "
        "WHERE leg_position IS NOT NULL"
    )
    db.commit()
except Exception:
    db.rollback()


# ---------------------------------------------------------------------------
# 2. binary_closure — closure table for fast subtree / ancestor queries
# ---------------------------------------------------------------------------
db.define_table(
    "binary_closure",
    Field("ancestor_id", "reference member_profile"),
    Field("descendant_id", "reference member_profile"),
    Field("depth", "integer"),  # 0 = self, 1 = child, ...
    Field("leg_side", "string"),  # 'LEFT' | 'RIGHT' relative to ancestor
)


# ---------------------------------------------------------------------------
# 3. product
# ---------------------------------------------------------------------------
db.define_table(
    "product",
    Field("sku", "string", unique=True),
    Field("name", "string"),
    Field("description", "text", default=None),
    Field("retail_price", "double", default=0),
    Field("member_price", "double", default=0),
    Field("bv", "double", default=0),  # Business Volume
    Field("pv", "double", default=0),  # Personal Volume
    Field("stock_qty", "integer", default=0),
    Field("is_starter_kit", "boolean", default=False),
    Field("is_active", "boolean", default=True),
    Field("image_url", "string", default=None),
)


# ---------------------------------------------------------------------------
# 4. orders + order_item
# ---------------------------------------------------------------------------
db.define_table(
    "orders",
    Field("order_no", "string", unique=True),
    Field("buyer_id", "reference auth_user", default=None),  # None for guest retail
    Field("credited_member_id", "reference member_profile", default=None),
    Field("order_type", "string"),  # 'member_purchase' | 'retail_order'
    Field("total_amount", "double", default=0),
    Field("total_bv", "double", default=0),
    Field("total_pv", "double", default=0),
    Field("status", "string", default="PENDING"),
    Field("payment_ref", "string", unique=True),  # idempotency key
    Field("paid_at", "datetime", default=None),
    Field("created_on", "datetime", default=_now),
)

db.define_table(
    "order_item",
    Field("order_id", "reference orders"),
    Field("product_id", "reference product"),
    Field("qty", "integer"),
    Field("unit_price", "double"),
    Field("unit_bv", "double"),
    Field("unit_pv", "double"),
    Field("line_total", "double"),
)


# ---------------------------------------------------------------------------
# 5. compensation_config — DB-driven plan rules (single active row)
# ---------------------------------------------------------------------------
db.define_table(
    "compensation_config",
    Field("direct_referral_bv_pct", "double", default=10),  # % of starter-kit BV
    Field("pairing_ratio", "string", default="1:1"),
    Field("pairing_bv_unit", "double", default=100),  # BV per pair
    Field("pairing_bonus_per_unit", "double", default=10),  # currency per pair
    Field("daily_pair_cap_by_rank", "json", default={}),
    Field("max_carry_bv", "double", default=1000),
    Field("inactive_flush_days", "integer", default=30),
    Field("matching_bonus_pcts_json", "json", default=[10, 5, 3]),
    Field("unilevel_pcts_json", "json", default=[5, 3, 2]),
    Field("min_monthly_pv_active", "double", default=50),
)


# ---------------------------------------------------------------------------
# 6. wallet_ledger — append-only immutable ledger
# ---------------------------------------------------------------------------
db.define_table(
    "wallet_ledger",
    Field("member_id", "reference member_profile"),
    Field("entry_type", "string"),
    Field("amount", "double"),  # signed: +credit, -debit
    Field("reference_type", "string", default=None),
    Field("reference_id", "integer", default=None),
    Field("idempotency_key", "string", unique=True),
    Field("description", "string", default=None),
    Field("created_on", "datetime", default=_now),
)


# ---------------------------------------------------------------------------
# 7. pairing_cycle_log
# ---------------------------------------------------------------------------
db.define_table(
    "pairing_cycle_log",
    Field("member_id", "reference member_profile"),
    Field("cycle_date", "date"),
    Field("left_bv_in", "double", default=0),
    Field("right_bv_in", "double", default=0),
    Field("matched_bv", "double", default=0),
    Field("pairs_paid", "double", default=0),
    Field("pairs_capped", "double", default=0),
    Field("bv_flushed", "double", default=0),
    Field("bonus_amount", "double", default=0),
    Field("created_on", "datetime", default=_now),
)


# ---------------------------------------------------------------------------
# 8. withdrawal_request
# ---------------------------------------------------------------------------
db.define_table(
    "withdrawal_request",
    Field("member_id", "reference member_profile"),
    Field("amount", "double"),
    Field("payout_method", "string"),
    Field("account_details", "string", default=None),
    Field("status", "string", default="PENDING"),
    Field("reviewed_by", "reference auth_user", default=None),
    Field("reviewed_on", "datetime", default=None),
    Field("created_on", "datetime", default=_now),
)


# ---------------------------------------------------------------------------
# 9. audit_log
# ---------------------------------------------------------------------------
db.define_table(
    "audit_log",
    Field("actor_id", "reference auth_user", default=None),
    Field("action", "string"),
    Field("entity_type", "string", default=None),
    Field("entity_id", "integer", default=None),
    Field("details", "json", default=None),
    Field("created_on", "datetime", default=_now),
)


# ---------------------------------------------------------------------------
# 10. contact_message — public "contact us" submissions
# ---------------------------------------------------------------------------
db.define_table(
    "contact_message",
    Field("name", "string"),
    Field("email", "string"),
    Field("message", "text"),
    Field("created_on", "datetime", default=_now),
)
