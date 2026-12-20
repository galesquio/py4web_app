import datetime
import json
import uuid
from types import SimpleNamespace

from py4web import action, request, redirect, URL, abort, response

from .common import (
    db, session, auth, flash, roles, has_role, grant_role, is_admin, navbar,
)
from . import models  # noqa: F401  (ensure tables are defined)
from .services import tree_service, commission_service, wallet_service
from .services.tree_service import (
    place_member, get_downline_tree, get_sponsor_lineage,
    member_name, generate_member_code,
)
from .services.commission_service import (
    get_config, process_paid_order, run_daily_pairing_cycle,
    reverse_order_commissions,
)
from .services.wallet_service import (
    get_balance, get_ledger, request_withdrawal,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _current_member():
    """member_profile row for the logged-in user, or None."""
    if not auth.user_id:
        return None
    return db(db.member_profile.user_id == auth.user_id).select().first()


def _require_member():
    member = _current_member()
    if member is None:
        redirect(URL("register"))
    return member


def _admin_or_403():
    if not is_admin():
        abort(403)


def _gen_order_no():
    return "ORD" + uuid.uuid4().hex[:10].upper()


def _gen_payment_ref():
    return "PAY" + uuid.uuid4().hex[:12]


def _create_order(order_type, credited_member_id, items, buyer_id=None):
    """items: list of (product_id, qty). Computes totals and persists."""
    total_amount = 0.0
    total_bv = 0.0
    total_pv = 0.0
    lines = []
    for product_id, qty in items:
        product = db.product(product_id)
        if product is None:
            continue
        price = product.member_price if order_type == "member_purchase" else product.retail_price
        lines.append(
            dict(
                product=product, qty=qty, price=price,
                bv=product.bv, pv=product.pv,
            )
        )
        total_amount += price * qty
        total_bv += (product.bv or 0) * qty
        total_pv += (product.pv or 0) * qty

    order_id = db.orders.insert(
        order_no=_gen_order_no(),
        buyer_id=buyer_id,
        credited_member_id=credited_member_id,
        order_type=order_type,
        total_amount=round(total_amount, 2),
        total_bv=round(total_bv, 2),
        total_pv=round(total_pv, 2),
        status="PAID",
        payment_ref=_gen_payment_ref(),
        paid_at=datetime.datetime.utcnow(),
    )
    for ln in lines:
        db.order_item.insert(
            order_id=order_id,
            product_id=ln["product"].id,
            qty=ln["qty"],
            unit_price=ln["price"],
            unit_bv=ln["bv"],
            unit_pv=ln["pv"],
            line_total=round(ln["price"] * ln["qty"], 2),
        )
    db.commit()
    return db.orders(order_id)


# ---------------------------------------------------------------------------
# Public
# ---------------------------------------------------------------------------
@action("index", method=["GET"])
@action.uses("index.html", session, db, flash, navbar)
def index():
    member = _current_member()
    products = db(db.product.is_active == True).select(limitby=(0, 4))  # noqa: E712
    return dict(title="Home", member=member, logged_in=auth.is_logged_in, products=products)


@action("top_earners", method=["GET"])
@action.uses("top_earners.html", session, db, flash, navbar)
def top_earners():
    total = db.wallet_ledger.amount.sum()
    rows = db(db.wallet_ledger.amount > 0).select(
        db.wallet_ledger.member_id, total,
        groupby=db.wallet_ledger.member_id,
        orderby=~total,
        limitby=(0, 12),
    )
    earners = []
    position = 0
    for r in rows:
        member = db.member_profile(r.wallet_ledger.member_id)
        if member:
            position += 1
            earners.append(SimpleNamespace(
                position=position,
                code=member.member_code,
                name=member_name(member),
                rank=member.rank,
                earned=round(r[total], 2),
            ))
    return dict(title="Top Performers", earners=earners)


@action("about", method=["GET"])
@action.uses("about.html", session, db, flash, navbar)
def about():
    return dict(title="About Us")


@action("contact", method=["GET", "POST"])
@action.uses("contact.html", session, db, flash, navbar)
def contact():
    if request.method == "POST":
        name = (request.params.get("name") or "").strip()
        email = (request.params.get("email") or "").strip()
        message = (request.params.get("message") or "").strip()
        if name and email and message:
            db.contact_message.insert(name=name, email=email, message=message)
            db.commit()
            flash.set("Thanks, %s! We'll get back to you soon." % name)
            redirect(URL("contact"))
    return dict(title="Contact Us")


@action("shop", method=["GET", "POST"])
@action.uses("shop.html", session, db, flash, navbar)
def shop():
    products = db(db.product.is_active == True).select()  # noqa: E712
    message = None
    if request.method == "POST":
        # Guest retail checkout attributed to a referral member_code.
        referral = (request.params.get("referral") or "").strip()
        product_id = request.params.get("product_id")
        qty = int(request.params.get("qty") or 1)
        credited = None
        if referral:
            credited = db(db.member_profile.member_code == referral.upper()).select().first()
        if product_id and credited:
            order = _create_order("retail_order", credited.id, [(int(product_id), qty)])
            process_paid_order(order.id)
            flash.set("Order placed — credited to %s" % credited.member_code)
            redirect(URL("shop"))
        elif product_id:
            message = "Enter a valid referral member code to place a retail order."
    return dict(title="Shop", products=products, message=message, referral=request.params.get("referral", ""))


@action("register", method=["GET", "POST"])
@action.uses("register.html", session, db, flash, navbar)
def register():
    sponsor_code = (request.params.get("sponsor") or "").strip().upper()
    leg = (request.params.get("leg") or "").strip().upper()
    error = None

    if request.method == "POST":
        email = (request.params.get("email") or "").strip().lower()
        password = request.params.get("password") or ""
        first_name = (request.params.get("first_name") or "").strip()
        last_name = (request.params.get("last_name") or "").strip()
        sponsor_code = (request.params.get("sponsor") or "").strip().upper()
        leg = (request.params.get("leg") or "").strip().upper()

        res = auth.register(
            dict(email=email, password=password, first_name=first_name, last_name=last_name),
            send=False,
        )
        if res.get("errors"):
            error = "; ".join(str(e) for e in res["errors"].values())
        else:
            user_id = res["id"]
            sponsor = None
            if sponsor_code:
                sponsor = db(db.member_profile.member_code == sponsor_code).select().first()
            member_id = db.member_profile.insert(
                user_id=user_id,
                member_code=generate_member_code(),
                spillover_pref="AUTO_WEAK",
            )
            db.commit()
            place_member(sponsor.id if sponsor else None, member_id, leg if leg in ("LEFT", "RIGHT") else None)
            grant_role(user_id, "member")
            auth.store_user_in_session(user_id)
            flash.set("Welcome! Your member code is %s" % db.member_profile(member_id).member_code)
            redirect(URL("dashboard"))

    return dict(title="Register", sponsor_code=sponsor_code, leg=leg, error=error)


@action("login", method=["GET", "POST"])
@action.uses("login.html", session, db, flash, navbar)
def login():
    error = None
    if request.method == "POST":
        email = (request.params.get("email") or "").strip()
        password = request.params.get("password") or ""
        user, err = auth.login(email, password)
        if user:
            auth.store_user_in_session(user.id)
            redirect(URL("dashboard"))
        error = err
    return dict(title="Login", error=error)


@action("logout")
@action.uses(session)
def logout():
    session.clear()
    redirect(URL("index"))


# ---------------------------------------------------------------------------
# Member portal
# ---------------------------------------------------------------------------
@action("dashboard", method=["GET"])
@action.uses("dashboard.html", auth.user, session, db, flash, navbar)
def dashboard():
    member = _require_member()
    balance = get_balance(member.id)
    left_link = URL("register", vars=dict(sponsor=member.member_code, leg="LEFT"), scheme=True)
    right_link = URL("register", vars=dict(sponsor=member.member_code, leg="RIGHT"), scheme=True)
    return dict(
        title="Dashboard",
        member=member,
        name=member_name(member),
        balance=balance,
        left_link=left_link,
        right_link=right_link,
    )


@action("genealogy", method=["GET"])
@action.uses("genealogy.html", auth.user, session, db, flash, navbar)
def genealogy():
    member = _require_member()
    tree = get_downline_tree(member.id, max_depth=4)
    lineage = get_sponsor_lineage(member.id, max_depth=5)
    return dict(
        title="Genealogy",
        member=member,
        tree_json=json.dumps(tree),
        lineage_json=json.dumps(lineage),
    )


@action("genealogy/api/tree", method=["GET"])
@action.uses(auth.user, session, db)
def genealogy_tree_api():
    member = _require_member()
    target = request.params.get("member_id")
    target_id = int(target) if target and target.isdigit() else member.id
    response.headers["Content-Type"] = "application/json"
    return dict(tree=get_downline_tree(target_id, max_depth=4))


@action("genealogy/api/lineage", method=["GET"])
@action.uses(auth.user, session, db)
def genealogy_lineage_api():
    member = _require_member()
    target = request.params.get("member_id")
    target_id = int(target) if target and target.isdigit() else member.id
    return dict(lineage=get_sponsor_lineage(target_id, max_depth=5))


@action("genealogy/api/search", method=["GET"])
@action.uses(auth.user, session, db)
def genealogy_search_api():
    member = _require_member()
    q = (request.params.get("q") or "").strip()
    rows = []
    if q:
        query = db.member_profile.member_code.contains(q)
        # also match by user name
        user_ids = db(db.auth_user.email.contains(q)).select(db.auth_user.id)
        if user_ids:
            query |= db.member_profile.user_id.belongs([u.id for u in user_ids])
        for m in db(query).select(limitby=(0, 50)):
            rows.append(
                dict(
                    id=m.id, member_code=m.member_code, name=member_name(m),
                    rank=m.rank, is_active=m.is_active,
                )
            )
    return dict(results=rows)


@action("store", method=["GET", "POST"])
@action.uses("store.html", auth.user, session, db, flash, navbar)
def store():
    member = _require_member()
    if "cart" not in session:
        session["cart"] = {}
    if request.method == "POST":
        product_id = request.params.get("product_id")
        qty = int(request.params.get("qty") or 1)
        if product_id:
            cart = session["cart"]
            cart[product_id] = cart.get(product_id, 0) + qty
            session["cart"] = cart
            flash.set("Added to cart")
            redirect(URL("store"))
    products = db(db.product.is_active == True).select()  # noqa: E712
    cart = session.get("cart", {})
    cart_lines = []
    cart_total = 0.0
    for pid, qty in cart.items():
        p = db.product(int(pid))
        if p:
            cart_lines.append(dict(product=p, qty=qty, line=p.member_price * qty))
            cart_total += p.member_price * qty
    return dict(title="Store", member=member, products=products, cart_lines=cart_lines, cart_total=round(cart_total, 2), balance=get_balance(member.id))


@action("checkout", method=["POST"])
@action.uses(auth.user, session, db, flash, navbar)
def checkout():
    member = _require_member()
    cart = session.get("cart", {})
    pay_method = (request.params.get("pay_method") or "simulated").strip()
    if not cart:
        flash.set("Your cart is empty")
        redirect(URL("store"))
    items = [(int(pid), qty) for pid, qty in cart.items()]
    order = _create_order("member_purchase", member.id, items, buyer_id=auth.user_id)

    if pay_method == "wallet":
        balance = get_balance(member.id)
        if balance < order.total_amount:
            db(db.orders.id == order.id).delete()
            db.commit()
            flash.set("Insufficient wallet balance")
            redirect(URL("store"))
        wallet_service.record_entry(
            member.id, "ORDER_PAYMENT", -order.total_amount,
            reference_type="order", reference_id=order.id,
            idempotency_key=f"payment:{order.id}",
            description="Paid with e-wallet",
        )

    process_paid_order(order.id)
    session["cart"] = {}
    flash.set("Order %s placed" % order.order_no)
    redirect(URL("orders"))


@action("orders", method=["GET"])
@action.uses("orders.html", auth.user, session, db, flash, navbar)
def orders():
    member = _require_member()
    rows = db(db.orders.credited_member_id == member.id).select(orderby=~db.orders.id)
    return dict(title="Orders", orders=rows)


@action("wallet", method=["GET"])
@action.uses("wallet.html", auth.user, session, db, flash, navbar)
def wallet():
    member = _require_member()
    balance = get_balance(member.id)
    ledger = get_ledger(member.id)
    # breakdown by entry type
    total = db.wallet_ledger.amount.sum()
    breakdown = {}
    for t in models.LEDGER_ENTRY_TYPES:
        row = db((db.wallet_ledger.member_id == member.id) & (db.wallet_ledger.entry_type == t)).select(total).first()
        val = round(row[total], 2) if row and row[total] is not None else 0.0
        if val:
            breakdown[t] = val
    return dict(title="Wallet", member=member, balance=balance, ledger=ledger, breakdown=breakdown)


@action("withdrawals", method=["GET", "POST"])
@action.uses("withdrawals.html", auth.user, session, db, flash, navbar)
def withdrawals():
    member = _require_member()
    if request.method == "POST":
        try:
            amount = float(request.params.get("amount") or 0)
            method = (request.params.get("payout_method") or "").strip()
            details = (request.params.get("account_details") or "").strip()
            request_withdrawal(member.id, amount, method, details)
            flash.set("Withdrawal requested")
        except (ValueError, TypeError) as e:
            flash.set("Error: %s" % e)
        redirect(URL("withdrawals"))
    balance = get_balance(member.id)
    rows = db(db.withdrawal_request.member_id == member.id).select(orderby=~db.withdrawal_request.id)
    return dict(title="Withdrawals", member=member, balance=balance, withdrawals=rows)


# ---------------------------------------------------------------------------
# Admin console
# ---------------------------------------------------------------------------
@action("admin/dashboard", method=["GET"])
@action.uses("admin/dashboard.html", auth.user, session, db, navbar)
def admin_dashboard():
    _admin_or_403()
    total_bv = db.orders.total_bv.sum()
    bv = db(db.orders.status.belongs(("PAID", "FULFILLED"))).select(total_bv).first()
    total_sales_bv = round(bv[total_bv], 2) if bv and bv[total_bv] is not None else 0.0

    commissions = db.wallet_ledger.amount.sum()
    paid = db(db.wallet_ledger.amount > 0).select(commissions).first()
    total_commissions = round(paid[commissions], 2) if paid and paid[commissions] is not None else 0.0

    payout_ratio = (total_commissions / total_sales_bv * 100.0) if total_sales_bv else 0.0
    pending = db(db.withdrawal_request.status == "PENDING").count()
    return dict(
        title="Admin",
        total_sales_bv=total_sales_bv,
        total_commissions=total_commissions,
        payout_ratio=round(payout_ratio, 2),
        pending_withdrawals=pending,
    )


@action("admin/products", method=["GET", "POST"])
@action.uses("admin/products.html", auth.user, session, db, flash, navbar)
def admin_products():
    _admin_or_403()
    if request.method == "POST":
        if request.params.get("delete"):
            db(db.product.id == int(request.params.get("delete"))).delete()
            db.commit()
            flash.set("Deleted")
            redirect(URL("admin/products"))
        pid = request.params.get("id")
        data = dict(
            sku=(request.params.get("sku") or "").strip(),
            name=(request.params.get("name") or "").strip(),
            description=request.params.get("description") or "",
            retail_price=float(request.params.get("retail_price") or 0),
            member_price=float(request.params.get("member_price") or 0),
            bv=float(request.params.get("bv") or 0),
            pv=float(request.params.get("pv") or 0),
            stock_qty=int(request.params.get("stock_qty") or 0),
            is_starter_kit=bool(request.params.get("is_starter_kit")),
            is_active=bool(request.params.get("is_active")),
        )
        if pid:
            db(db.product.id == int(pid)).update(**data)
        else:
            db.product.insert(**data)
        db.commit()
        db.audit_log.insert(actor_id=auth.user_id, action="product_save", entity_type="product", entity_id=pid or None)
        db.commit()
        flash.set("Saved")
        redirect(URL("admin/products"))
    products = db(db.product).select(orderby=db.product.name)
    edit = None
    if request.params.get("edit"):
        edit = db.product(int(request.params.get("edit")))
    return dict(title="Products", products=products, edit=edit)


@action("admin/orders", method=["GET", "POST"])
@action.uses("admin/orders.html", auth.user, session, db, flash, navbar)
def admin_orders():
    _admin_or_403()
    if request.method == "POST":
        order_id = int(request.params.get("order_id") or 0)
        new_status = (request.params.get("status") or "").strip()
        order = db.orders(order_id)
        if order and new_status in models.ORDER_STATUSES:
            order.update_record(status=new_status)
            db.commit()
            if new_status == "PAID":
                process_paid_order(order_id)
            elif new_status in ("REFUNDED", "RETURNED"):
                reverse_order_commissions(order_id)
            db.audit_log.insert(actor_id=auth.user_id, action="order_status", entity_type="order", entity_id=order_id, details=dict(status=new_status))
            db.commit()
        flash.set("Updated")
        redirect(URL("admin/orders"))
    orders = db(db.orders).select(orderby=~db.orders.id)
    return dict(title="Orders", orders=orders, statuses=models.ORDER_STATUSES)


@action("admin/config", method=["GET", "POST"])
@action.uses("admin/config.html", auth.user, session, db, flash, navbar)
def admin_config():
    _admin_or_403()
    config = get_config()
    if request.method == "POST":
        db(db.compensation_config.id == config.id).update(
            direct_referral_bv_pct=float(request.params.get("direct_referral_bv_pct") or 0),
            pairing_bv_unit=float(request.params.get("pairing_bv_unit") or 100),
            pairing_bonus_per_unit=float(request.params.get("pairing_bonus_per_unit") or 10),
            max_carry_bv=float(request.params.get("max_carry_bv") or 0),
            min_monthly_pv_active=float(request.params.get("min_monthly_pv_active") or 0),
            daily_pair_cap_by_rank=json.loads(request.params.get("daily_pair_cap_by_rank") or "{}"),
            matching_bonus_pcts_json=json.loads(request.params.get("matching_bonus_pcts_json") or "[]"),
            unilevel_pcts_json=json.loads(request.params.get("unilevel_pcts_json") or "[]"),
        )
        db.commit()
        db.audit_log.insert(actor_id=auth.user_id, action="config_update", entity_type="config", entity_id=config.id)
        db.commit()
        flash.set("Configuration saved")
        redirect(URL("admin/config"))
    config = get_config()
    return dict(
        title="Configuration",
        config=config,
        cap_json=json.dumps(config.daily_pair_cap_by_rank),
        matching_json=json.dumps(config.matching_bonus_pcts_json),
        unilevel_json=json.dumps(config.unilevel_pcts_json),
    )


@action("admin/pairing", method=["GET", "POST"])
@action.uses("admin/pairing.html", auth.user, session, db, flash, navbar)
def admin_pairing():
    _admin_or_403()
    preview = []
    executed = None
    if request.method == "POST":
        dry = request.params.get("dry_run") == "1"
        results = run_daily_pairing_cycle(dry_run=dry)
        if dry:
            preview = results
        else:
            executed = results
    return dict(title="Pairing", preview=preview, executed=executed)


@action("admin/withdrawals", method=["GET", "POST"])
@action.uses("admin/withdrawals.html", auth.user, session, db, flash, navbar)
def admin_withdrawals():
    _admin_or_403()
    if request.method == "POST":
        wid = int(request.params.get("wid") or 0)
        new_status = (request.params.get("status") or "").strip()
        req = db.withdrawal_request(wid)
        if req and new_status in models.WITHDRAWAL_STATUSES:
            req.update_record(status=new_status, reviewed_by=auth.user_id, reviewed_on=datetime.datetime.utcnow())
            db.commit()
            db.audit_log.insert(actor_id=auth.user_id, action="withdrawal_review", entity_type="withdrawal", entity_id=wid, details=dict(status=new_status))
            db.commit()
        flash.set("Updated")
        redirect(URL("admin/withdrawals"))
    rows = db(db.withdrawal_request).select(orderby=~db.withdrawal_request.id)
    return dict(title="Withdrawals", withdrawals=rows, statuses=models.WITHDRAWAL_STATUSES)
