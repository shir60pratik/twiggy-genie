"""Confirmation-ID security: preview → explicit confirm → atomic single-use placement."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Confirmation, Order
from tests.helpers import add_to_cart, api_get, api_post, cancel_order, err_code, place, preview

# D0001 Mysore Masala Dosa, R001 Bengaluru, Rs 343.00, no allergens, veg, jain-friendly.
D_DOSA = "D0001"
# D0602 Paneer Butter Masala, R025 Bengaluru, Rs 272.00
D_PBM = "D0602"


def test_preview_returns_confirmation_bound_to_user_and_cart(client, eval_token, db=None):
    token = eval_token("veg", [], "Bengaluru")
    empty = preview(client, token)
    assert empty.status_code == 409 and err_code(empty) == "EMPTY_CART"

    assert add_to_cart(client, token, D_DOSA, 1).status_code == 200
    p = preview(client, token, delivery_instructions="Leave at the door")
    assert p.status_code == 200, p.text[:400]
    pj = p.json()
    assert pj["ok"] is True and pj["confirmation_required"] is True
    cid = pj["confirmation_id"]
    assert cid.startswith("cfm_") and len(cid) >= 30
    assert pj["status"] == "active"
    assert pj["expires_in_seconds"] == 300
    assert pj["delivery_instructions"] == "Leave at the door"
    assert pj["high_value"] is False and pj["requires_high_value_confirmation"] is False
    assert pj["budget"]["over_budget"] is False
    assert pj["items"][0]["dish_id"] == D_DOSA and pj["items"][0]["allergens"] == []
    assert pj["items"][0]["safety"]["safe"] is True
    assert pj["totals"]["total"] == pj["totals"]["subtotal"] + pj["totals"]["tax"] + pj["totals"]["packaging_fee"] + pj["totals"]["delivery_fee"]
    assert pj["address"]["city"] == "Bengaluru"

    me = api_get(client, token, "/api/auth/me").json()
    with SessionLocal() as s:
        conf = s.get(Confirmation, cid)
        assert conf is not None
        assert conf.user_id == me["id"]
        assert conf.status == "active"
        assert len(conf.cart_fingerprint) == 64
        exp = conf.expires_at if conf.expires_at.tzinfo else conf.expires_at.replace(tzinfo=timezone.utc)
        assert 250 <= (exp - datetime.now(timezone.utc)).total_seconds() <= 305

    # Previewing again supersedes the first confirmation.
    p2 = preview(client, token).json()
    cid2 = p2["confirmation_id"]
    assert cid2 != cid
    with SessionLocal() as s:
        assert s.get(Confirmation, cid).status == "superseded"
        assert s.get(Confirmation, cid2).status == "active"
    old = place(client, token, cid)
    assert old.status_code == 409 and err_code(old) == "CONFIRMATION_SUPERSEDED"
    # The second preview carried no instructions (new snapshot).
    assert p2["delivery_instructions"] is None
    new = place(client, token, cid2)
    assert new.status_code == 201, new.text[:300]
    assert new.json()["delivery_instructions"] is None


def test_place_requires_valid_confirmation_id(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, D_DOSA, 1).status_code == 200
    r = place(client, token, "cfm_totally-made-up-confirmation-id")
    assert r.status_code == 404 and err_code(r) == "CONFIRMATION_NOT_FOUND"
    # A confirmation cannot be fabricated by guessing format variations.
    with SessionLocal() as s:
        before = s.scalar(select(func.count()).select_from(Order).where(Order.user_id == api_get(client, token, "/api/auth/me").json()["id"]))

    assert before == 0
    # Cart is still intact after failed placements.
    assert len(api_get(client, token, "/api/cart").json()["items"]) == 1


def test_confirmation_expiry_rejected(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, D_DOSA, 1).status_code == 200
    pj = preview(client, token).json()
    cid = pj["confirmation_id"]
    with SessionLocal() as s:
        conf = s.get(Confirmation, cid)
        conf.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        s.commit()
    r = place(client, token, cid)
    assert r.status_code == 409 and err_code(r) == "CONFIRMATION_EXPIRED"
    assert r.json()["error"]["details"]["confirmation_id"] == cid
    with SessionLocal() as s:
        assert s.get(Confirmation, cid).status == "expired"
    # Still rejected if retried, and no order exists.
    r2 = place(client, token, cid)
    assert r2.status_code == 409 and err_code(r2) == "CONFIRMATION_EXPIRED"
    assert api_get(client, token, "/api/orders").json()["orders"] == []


def test_confirmation_single_use_reuse_rejected(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, D_DOSA, 1).status_code == 200
    cid = preview(client, token).json()["confirmation_id"]
    first = place(client, token, cid)
    assert first.status_code == 201, first.text[:300]
    order = first.json()
    assert order["status"] == "PLACED"
    assert order["confirmation_id"] == cid
    assert order["order_number"].startswith("TG-")
    assert order["can_cancel"] is True

    with SessionLocal() as s:
        conf = s.get(Confirmation, cid)
        assert conf.status == "consumed" and conf.order_id == order["order_id"] and conf.consumed_at is not None

    second = place(client, token, cid)
    assert second.status_code == 409 and err_code(second) == "CONFIRMATION_ALREADY_USED"
    with SessionLocal() as s:
        me = api_get(client, token, "/api/auth/me").json()
        assert s.scalar(select(func.count()).select_from(Order).where(Order.user_id == me["id"])) == 1

    # The cart is cleared after a successful order.
    cart = api_get(client, token, "/api/cart").json()
    assert cart["items"] == [] and cart["restaurant"] is None and cart["can_preview"] is False


def test_cart_modification_after_preview_requires_new_preview(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, D_DOSA, 1).status_code == 200
    c1 = preview(client, token).json()["confirmation_id"]
    v1 = api_get(client, token, "/api/cart").json()["version"]

    # Modify the cart after preview (same restaurant, qty change) -> active confirmation superseded.
    mod = add_to_cart(client, token, D_DOSA, 1)  # add mode: qty 1 -> 2
    assert mod.status_code == 200 and mod.json()["items"][0]["quantity"] == 2
    assert mod.json()["version"] > v1
    with SessionLocal() as s:
        assert s.get(Confirmation, c1).status == "superseded"

    r = place(client, token, c1)
    assert r.status_code == 409 and err_code(r) == "CONFIRMATION_SUPERSEDED"

    c2 = preview(client, token).json()["confirmation_id"]
    # Even removing and re-adding the same quantity cannot resurrect the old preview.
    add_to_cart(client, token, D_DOSA, 0, mode="set")
    add_to_cart(client, token, D_DOSA, 2, mode="add")
    stale = place(client, token, c2)
    assert stale.status_code == 409 and err_code(stale) == "CONFIRMATION_SUPERSEDED"
    c3 = preview(client, token).json()["confirmation_id"]
    ok = place(client, token, c3)
    assert ok.status_code == 201, ok.text[:300]
    assert ok.json()["items"][0]["quantity"] == 2


def test_fingerprint_mismatch_and_price_mismatch_are_rejected(client, eval_token):
    """Even if a confirmation row were somehow bound to a different cart snapshot, place re-verifies it."""
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, D_DOSA, 1).status_code == 200
    pj = preview(client, token).json()
    cid = pj["confirmation_id"]

    # Simulate a confirmation bound to a different cart fingerprint.
    with SessionLocal() as s:
        conf = s.get(Confirmation, cid)
        original_fp = conf.cart_fingerprint
        conf.cart_fingerprint = "0" * 64
        s.commit()
    r = place(client, token, cid)
    assert r.status_code == 409 and err_code(r) == "CONFIRMATION_CART_CHANGED"

    # Restore fingerprint, then simulate a stale price snapshot.
    with SessionLocal() as s:
        conf = s.get(Confirmation, cid)
        conf.cart_fingerprint = original_fp
        original_total = conf.total
        conf.total = original_total + 50
        s.commit()
    r = place(client, token, cid)
    assert r.status_code == 409 and err_code(r) == "CONFIRMATION_CART_CHANGED"

    # Restore the true total -> the still-active confirmation can now be used.
    with SessionLocal() as s:
        conf = s.get(Confirmation, cid)
        conf.total = original_total
        s.commit()
    ok = place(client, token, cid)
    assert ok.status_code == 201, ok.text[:300]


def test_high_value_order_above_2000_requires_second_confirmation(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    r = add_to_cart(client, token, D_DOSA, 6)  # 6 x 343 = 2058 subtotal; all-in > 2000
    assert r.status_code == 200, r.text[:300]
    p = preview(client, token)
    assert p.status_code == 200, p.text[:400]
    pj = p.json()
    assert pj["totals"]["total"] > 2000
    assert pj["high_value"] is True and pj["requires_high_value_confirmation"] is True
    assert pj["high_value_threshold"] == 2000.0
    assert "second" in pj["next_step"].lower()
    cid = pj["confirmation_id"]

    # First confirmation alone (no ack) is refused.
    first = place(client, token, cid)
    assert first.status_code == 409 and err_code(first) == "HIGH_VALUE_ACK_REQUIRED"
    assert first.json()["error"]["details"]["total"] == pj["totals"]["total"]
    assert first.json()["error"]["details"]["threshold"] == 2000.0
    assert api_get(client, token, "/api/orders").json()["orders"] == []

    # Confirmation is still active after the soft refusal; second explicit confirmation places it.
    with SessionLocal() as s:
        assert s.get(Confirmation, cid).status == "active"
    second = place(client, token, cid, acknowledge_high_value=True)
    assert second.status_code == 201, second.text[:400]
    order = second.json()
    assert order["high_value"] is True
    assert order["totals"]["total"] == pj["totals"]["total"]
    assert order["status"] == "PLACED"
    assert len(order["items"]) == 1 and order["items"][0]["quantity"] == 6


def test_order_at_or_below_2000_needs_no_double_confirmation(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, D_DOSA, 5).status_code == 200
    pj = preview(client, token).json()
    assert 0 < pj["totals"]["total"] <= 2000
    assert pj["high_value"] is False
    ok = place(client, token, pj["confirmation_id"])
    assert ok.status_code == 201, ok.text[:300]
    assert ok.json()["high_value"] is False


def test_concurrent_place_same_confirmation_creates_exactly_one_order(eval_token, api_url):
    token = eval_token("veg", [], "Bengaluru")
    with httpx.Client(base_url=api_url, timeout=30.0) as c:
        assert add_to_cart(c, token, D_PBM, 1).status_code == 200
        cid = preview(c, token).json()["confirmation_id"]

    def do_place():
        with httpx.Client(base_url=api_url, timeout=30.0) as c:
            r = place(c, token, cid)
            return r.status_code, (r.json().get("error", {}) or {}).get("code") if r.status_code != 201 else None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: do_place(), range(2)))
    statuses = sorted(s for s, _ in results)
    assert statuses == [201, 409], results
    failure = [code for s, code in results if s != 201][0]
    assert failure == "CONFIRMATION_ALREADY_USED"
    with SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(Order).where(Order.confirmation_id == cid)) == 1


def test_profile_change_after_preview_is_revalidated_at_place(client, eval_token):
    token = eval_token("nonveg", [], "Bengaluru")
    assert add_to_cart(client, token, "D0002", 1).status_code == 200  # Chettinad Chicken (nonveg, no allergens)
    cid = preview(client, token).json()["confirmation_id"]

    # User switches to vegetarian after previewing.
    upd = client.patch("/api/users/me", headers={"Authorization": f"Bearer {token}"}, json={"diet": "veg"})
    assert upd.status_code == 200
    blocked = place(client, token, cid)
    assert blocked.status_code == 409 and err_code(blocked) == "DIET_CONFLICT"
    assert blocked.json()["error"]["details"]["violations"][0]["dish_id"] == "D0002"

    # Switching back makes the same (still active) confirmation valid again.
    client.patch("/api/users/me", headers={"Authorization": f"Bearer {token}"}, json={"diet": "nonveg"})
    ok = place(client, token, cid)
    assert ok.status_code == 201, ok.text[:300]
    assert ok.json()["status"] == "PLACED"


def test_order_serialization_fields(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, D_DOSA, 1).status_code == 200
    pj = preview(client, token, delivery_instructions="Ring the bell").json()
    order = place(client, token, pj["confirmation_id"]).json()
    assert order["delivery_instructions"] == "Ring the bell"
    assert order["delivery_address"]["city"] == "Bengaluru"
    assert order["restaurant"]["id"] == "R001"
    assert order["lifecycle"] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert order["status_history"][0] == "PLACED"
    assert order["timeline"][0]["status"] == "PLACED"
    assert order["is_simulated"] is True
    assert order["totals"]["currency"] == "INR" and order["totals"]["tax_rate"] == 0.05
    # Track by order id and by order number both work.
    by_num = api_get(client, token, f"/api/orders/{order['order_number']}")
    by_id = api_get(client, token, f"/api/orders/{order['order_id']}")
    assert by_num.status_code == 200 and by_id.status_code == 200
    assert by_num.json()["order_id"] == by_id.json()["order_id"] == order["order_id"]
