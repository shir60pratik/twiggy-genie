"""Order lifecycle simulator, cancellation rules, tracking isolation and SSE order updates."""
from __future__ import annotations

import time
from datetime import datetime, timezone

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Order, OrderEvent
from app.services.orders import CANCELLABLE, LIFECYCLE
from tests.helpers import (
    add_to_cart,
    api_get,
    cancel_order,
    collect_order_events,
    err_code,
    place,
    preview,
    quick_order,
)

D_FAST = "D0001"  # Mysore Masala Dosa: prep 10 min -> short ETA
D_SLOW = "D0008"  # Masala Dosa: prep 30 min -> longer window for cancellation tests


def _pin_order_clock(order_id: str, status: str | None = None) -> None:
    """Reset placed_at to now so the fast simulator doesn't race a cancellation assertion."""
    with SessionLocal() as s:
        o = s.get(Order, order_id)
        o.placed_at = datetime.now(timezone.utc)
        if status is not None:
            o.status = status
        s.commit()


def test_order_lifecycle_advances_to_delivered(client, eval_token, api_url):
    token = eval_token("veg", [], "Bengaluru")
    order = quick_order(client, token, D_FAST, 1)
    oid = order["order_id"]
    assert order["status"] == "PLACED"

    seen: list[str] = []
    deadline = time.time() + 20.0
    last = order
    while time.time() < deadline:
        r = api_get(client, token, f"/api/orders/{oid}")
        assert r.status_code == 200
        last = r.json()
        if not seen or seen[-1] != last["status"]:
            seen.append(last["status"])
        if last["status"] == "DELIVERED":
            break
        time.sleep(0.2)

    assert last["status"] == "DELIVERED", f"order never delivered; last status {last['status']}, seen {seen}"
    # Transitions observed via polling follow the lifecycle order (monotonic, no duplicates/skips backward).
    idx = [LIFECYCLE.index(s) for s in seen]
    assert idx == sorted(idx), seen
    assert seen[0] == "PLACED"
    # The persisted timeline contains the complete lifecycle with timestamps.
    statuses = [e["status"] for e in last["timeline"]]
    assert statuses == LIFECYCLE, statuses
    assert last["status_history"] == LIFECYCLE
    assert last["current_step"] == 4
    assert last["can_cancel"] is False
    for field in ("accepted_at", "preparing_at", "out_for_delivery_at", "delivered_at"):
        assert last[field] is not None, field
    assert last["estimated_delivery_at"] is not None
    # Delivered orders can no longer be cancelled.
    c = cancel_order(client, token, oid)
    assert c.status_code == 409 and err_code(c) == "ORDER_NOT_CANCELLABLE"
    assert c.json()["error"]["details"]["current_status"] == "DELIVERED"
    assert c.json()["error"]["details"]["cancellable_statuses"] == ["ACCEPTED", "PLACED"]

    # Order appears in list endpoint with item count.
    listed = api_get(client, token, "/api/orders").json()["orders"]
    mine = [o for o in listed if o["order_id"] == oid]
    assert mine and mine[0]["items_count"] == 1


def test_sse_order_events_stream_transitions_until_terminal(client, eval_token, api_url):
    token = eval_token("veg", [], "Bengaluru")
    order = quick_order(client, token, D_FAST, 1)
    oid = order["order_id"]
    snapshots = collect_order_events(api_url, token, oid, max_seconds=25.0)
    assert len(snapshots) >= 2, f"expected multiple SSE snapshots, got {len(snapshots)}"
    statuses = [s["status"] for s in snapshots]
    assert statuses[0] == "PLACED"
    assert statuses[-1] == "DELIVERED"
    idx = [LIFECYCLE.index(s) for s in statuses]
    assert idx == sorted(idx), statuses
    # Each snapshot is a complete, consistent order payload.
    for snap in snapshots:
        assert snap["order_id"] == oid
        assert snap["order_number"] == order["order_number"]
        assert snap["items"][0]["dish_id"] == D_FAST
        assert isinstance(snap["timeline"], list) and len(snap["timeline"]) >= 1
        assert snap["totals"]["currency"] == "INR"
    # Timeline grows across snapshots (new events are appended, never removed).
    lengths = [len(s["timeline"]) for s in snapshots]
    assert lengths == sorted(lengths)
    assert lengths[-1] == len(LIFECYCLE)


def test_cancel_while_placed_or_accepted_then_reject_second_cancel(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    order = quick_order(client, token, D_SLOW, 1)
    oid = order["order_id"]
    _pin_order_clock(oid, status="ACCEPTED")
    current = api_get(client, token, f"/api/orders/{oid}").json()
    assert current["status"] in CANCELLABLE
    assert current["can_cancel"] is True

    c = cancel_order(client, token, oid, "Changed my mind")
    assert c.status_code == 200, c.text[:300]
    cancelled = c.json()
    assert cancelled["status"] == "CANCELLED"
    assert cancelled["can_cancel"] is False
    assert cancelled["cancel_reason"] == "Changed my mind"
    assert cancelled["cancelled_at"] is not None
    assert cancelled["estimated_delivery_at"] is None
    assert cancelled["timeline"][-1]["status"] == "CANCELLED"
    assert api_get(client, token, f"/api/orders/{oid}").json()["status"] == "CANCELLED"

    # The simulator must not advance a cancelled order afterwards.
    with SessionLocal() as s:
        events_before = len(s.scalars(select(OrderEvent).where(OrderEvent.order_id == oid)).all())
    time.sleep(1.0)
    assert api_get(client, token, f"/api/orders/{oid}").json()["status"] == "CANCELLED"
    with SessionLocal() as s:
        assert len(s.scalars(select(OrderEvent).where(OrderEvent.order_id == oid)).all()) == events_before

    again = cancel_order(client, token, oid)
    assert again.status_code == 409 and err_code(again) == "ORDER_NOT_CANCELLABLE"
    assert again.json()["error"]["details"]["current_status"] == "CANCELLED"


def test_cancel_not_allowed_once_preparing(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    order = quick_order(client, token, D_SLOW, 1)
    oid = order["order_id"]
    _pin_order_clock(oid, status="PREPARING")
    r = cancel_order(client, token, oid)
    assert r.status_code == 409 and err_code(r) == "ORDER_NOT_CANCELLABLE"
    body = r.json()["error"]
    assert body["details"]["current_status"] == "PREPARING"
    assert body["details"]["cancellable_statuses"] == ["ACCEPTED", "PLACED"]
    assert "hint" in body["details"]
    # Order is still live and eventually gets delivered by the simulator.
    deadline = time.time() + 20.0
    status = "PREPARING"
    while time.time() < deadline:
        status = api_get(client, token, f"/api/orders/{oid}").json()["status"]
        if status == "DELIVERED":
            break
        time.sleep(0.25)
    assert status == "DELIVERED"


def test_cancel_by_order_number_and_tracking_by_number(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    order = quick_order(client, token, D_SLOW, 1)
    _pin_order_clock(order["order_id"], status="PLACED")
    r = cancel_order(client, token, order["order_number"].lower())
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    tracked = api_get(client, token, f"/api/orders/{order['order_number']}")
    assert tracked.status_code == 200 and tracked.json()["status"] == "CANCELLED"


def test_unknown_order_returns_404(client, eval_token):
    token = eval_token()
    for ref in ("does-not-exist", "TG-19700101-ABC123"):
        r = api_get(client, token, f"/api/orders/{ref}")
        assert r.status_code == 404 and err_code(r) == "ORDER_NOT_FOUND"
    r = cancel_order(client, token, "does-not-exist")
    assert r.status_code == 404 and err_code(r) == "ORDER_NOT_FOUND"


def test_cancelled_order_does_not_count_as_usual_history(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    order = quick_order(client, token, D_SLOW, 1)
    _pin_order_clock(order["order_id"], status="PLACED")
    assert cancel_order(client, token, order["order_id"]).status_code == 200
    usual = api_get(client, token, "/api/users/me/usual").json()["usual"]
    assert usual == []
