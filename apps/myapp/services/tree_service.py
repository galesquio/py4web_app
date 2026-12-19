"""Binary tree placement, BV propagation, and tree/lineage queries.

The binary tree is stored two ways:
  * ``member_profile.placement_parent_id`` / ``leg_position`` — the explicit
    parent/left-right links.
  * ``binary_closure`` — a closure table (ancestor, descendant, depth, leg_side)
    for fast subtree and ancestor traversal.
"""
import random
import string

from ..common import db


def generate_member_code(length=6):
    """Return a unique short member code like ``MAB12CD``."""
    alphabet = string.ascii_uppercase + string.digits
    while True:
        code = "M" + "".join(random.choices(alphabet, k=length))
        if db(db.member_profile.member_code == code).count() == 0:
            return code


def _child_in_leg(parent_id, leg):
    return (
        db(
            (db.member_profile.placement_parent_id == parent_id)
            & (db.member_profile.leg_position == leg)
        )
        .select()
        .first()
    )


def _choose_leg(parent, preferred_leg):
    """Pick the leg to descend into for a spillover placement."""
    pref = parent.spillover_pref
    if pref == "EXTREME_LEFT":
        return "LEFT"
    if pref == "EXTREME_RIGHT":
        return "RIGHT"
    if preferred_leg in ("LEFT", "RIGHT"):
        return preferred_leg
    # AUTO_WEAK: fill the weaker leg first (lower BV), tie -> LEFT
    return "LEFT" if (parent.left_bv or 0) <= (parent.right_bv or 0) else "RIGHT"


def _find_placement(start_id, preferred_leg):
    """Walk down from ``start_id`` to the next open slot.

    Returns ``(placement_parent_id, leg_position)``.
    """
    parent = db.member_profile(start_id)
    leg = _choose_leg(parent, preferred_leg)
    child = _child_in_leg(parent.id, leg)
    if child is None:
        return parent.id, leg
    # Recurse down the chosen leg (preferred_leg only applies to the first hop).
    return _find_placement(child.id, None)


def _insert_self_closure(member_id):
    db.binary_closure.insert(
        ancestor_id=member_id, descendant_id=member_id, depth=0, leg_side=None
    )


def _insert_closure_for(descendant_id, parent_id, leg):
    """Add closure rows for a newly placed member (self + every ancestor)."""
    _insert_self_closure(descendant_id)
    ancestors = db(db.binary_closure.descendant_id == parent_id).select()
    for anc in ancestors:
        db.binary_closure.insert(
            ancestor_id=anc.ancestor_id,
            descendant_id=descendant_id,
            depth=anc.depth + 1,
            leg_side=leg if anc.depth == 0 else anc.leg_side,
        )


def place_member(sponsor_id, new_member_id, preferred_leg=None):
    """Place ``new_member_id`` under ``sponsor_id`` in the binary tree.

    ``sponsor_id`` is the recruiter (personal sponsor). The binary placement
    parent is chosen by spillover (extreme-left / extreme-right / weaker-leg).
    A ``sponsor_id`` of None creates a root member.
    """
    new_member = db.member_profile(new_member_id)
    if new_member is None:
        raise ValueError("new member not found")

    try:
        if sponsor_id is None:
            new_member.update_record(
                sponsor_id=None, placement_parent_id=None, leg_position=None
            )
            _insert_self_closure(new_member_id)
        else:
            sponsor = db.member_profile(sponsor_id)
            if sponsor is None:
                raise ValueError("sponsor not found")
            parent_id, leg = _find_placement(sponsor_id, preferred_leg)
            new_member.update_record(
                sponsor_id=sponsor_id,
                placement_parent_id=parent_id,
                leg_position=leg,
            )
            _insert_closure_for(new_member_id, parent_id, leg)
        db.commit()
        return db.member_profile(new_member_id)
    except Exception:
        db.rollback()
        raise


def propagate_bv(credited_member_id, bv_amount, order_id=None):
    """Add ``bv_amount`` to the left/right BV of every binary ancestor.

    Uses the closure table to walk all ancestors in one query.
    """
    if not bv_amount:
        return
    ancestors = db(
        (db.binary_closure.descendant_id == credited_member_id)
        & (db.binary_closure.depth > 0)
    ).select()
    for anc in ancestors:
        member = db.member_profile(anc.ancestor_id)
        if member is None:
            continue
        if anc.leg_side == "LEFT":
            member.update_record(left_bv=(member.left_bv or 0) + bv_amount)
        elif anc.leg_side == "RIGHT":
            member.update_record(right_bv=(member.right_bv or 0) + bv_amount)
    db.commit()


def member_name(member_row):
    """Display name for a member (First Last, falling back to email)."""
    if member_row is None:
        return ""
    user = db.auth_user(member_row.user_id) if member_row.user_id else None
    if user:
        parts = [p for p in (user.first_name, user.last_name) if p]
        if parts:
            return " ".join(parts)
        if user.email:
            return user.email
    return member_row.member_code


def _node_dict(member_row):
    return {
        "id": member_row.id,
        "member_code": member_row.member_code,
        "name": member_name(member_row),
        "rank": member_row.rank,
        "is_active": member_row.is_active,
        "left_bv": member_row.left_bv or 0,
        "right_bv": member_row.right_bv or 0,
        "left_carry_bv": member_row.left_carry_bv or 0,
        "right_carry_bv": member_row.right_carry_bv or 0,
    }


def get_downline_tree(root_member_id, max_depth=4):
    """Nested binary placement tree (empty left/right slots become None)."""

    def build(member_id, depth):
        member = db.member_profile(member_id)
        node = _node_dict(member)
        if depth < max_depth:
            left = _child_in_leg(member.id, "LEFT")
            right = _child_in_leg(member.id, "RIGHT")
            node["left"] = build(left.id, depth + 1) if left else None
            node["right"] = build(right.id, depth + 1) if right else None
        return node

    return build(root_member_id, 0)


def get_sponsor_lineage(root_member_id, max_depth=5):
    """Sponsor lineage grouped by generation.

    Generation 1 = personally sponsored recruits, generation 2 = their
    recruits, etc. Returns a list of generations, each a list of node dicts
    (plus the matching BV already attributed — filled by the caller).
    """

    generations = [[] for _ in range(max_depth)]

    def walk(sponsor_id, depth):
        if depth > max_depth:
            return
        recruits = db(db.member_profile.sponsor_id == sponsor_id).select(
            orderby=db.member_profile.id
        )
        for r in recruits:
            generations[depth - 1].append(_node_dict(r))
            walk(r.id, depth + 1)

    walk(root_member_id, 1)
    return generations
