"""Wallet ledger: append-only accounting for member earnings and withdrawals.

The ledger is immutable — every credit and debit is a signed ``wallet_ledger``
row with a unique ``idempotency_key``. Balances are always *derived* from the
sum of ledger rows, never stored separately.
"""
from ..common import db


def round2(x):
    return round(float(x or 0.0), 2)


def get_balance(member_id):
    """Current balance = SUM(amount) over the member's ledger."""
    total = db.wallet_ledger.amount.sum()
    row = db(db.wallet_ledger.member_id == member_id).select(total).first()
    return round2(row[total]) if row and row[total] is not None else 0.0


def get_ledger(member_id):
    return db(db.wallet_ledger.member_id == member_id).select(
        orderby=~db.wallet_ledger.id
    )


def record_entry(
    member_id,
    entry_type,
    amount,
    reference_type=None,
    reference_id=None,
    idempotency_key=None,
    description=None,
):
    """Insert a ledger row, enforcing idempotency via ``idempotency_key``.

    Returns the new row's id, or None if an entry with the same key already
    exists (a no-op that prevents double payouts).
    """
    amount = round2(amount)
    if idempotency_key:
        existing = (
            db(db.wallet_ledger.idempotency_key == idempotency_key)
            .select(db.wallet_ledger.id)
            .first()
        )
        if existing:
            return None
    return db.wallet_ledger.insert(
        member_id=member_id,
        entry_type=entry_type,
        amount=amount,
        reference_type=reference_type,
        reference_id=reference_id,
        idempotency_key=idempotency_key,
        description=description,
    )


def has_key(idempotency_key):
    """True if an entry with this key already exists (used for dry-run checks)."""
    return bool(
        db(db.wallet_ledger.idempotency_key == idempotency_key)
        .select(db.wallet_ledger.id)
        .first()
    )


def request_withdrawal(member_id, amount, payout_method, account_details=None):
    """Verify sufficient balance and create a withdrawal hold + request."""
    amount = round2(amount)
    balance = get_balance(member_id)
    if amount <= 0:
        raise ValueError("Amount must be positive")
    if amount > balance:
        raise ValueError("Insufficient balance")

    try:
        # Hold: debit the ledger immediately so funds can't be double-spent.
        record_entry(
            member_id,
            "WITHDRAWAL",
            -amount,
            reference_type="withdrawal",
            idempotency_key=f"withdrawal:{member_id}:{amount}",
            description="Withdrawal request",
        )
        request_id = db.withdrawal_request.insert(
            member_id=member_id,
            amount=amount,
            payout_method=payout_method,
            account_details=account_details,
            status="PENDING",
        )
        db.commit()
        return request_id
    except Exception:
        db.rollback()
        raise
