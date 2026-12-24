"""MCP server tests using the official MCP Python SDK Streamable HTTP client.

Verifies: bearer authentication on /mcp, the exact eight tools, and that the MCP tools share the
same commerce backend rules (safety, ownership, confirmation IDs, high-value/budget acks).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Confirmation, Order, Restaurant
from tests.helpers import SdkMcpClient

EXPECTED_TOOLS = [
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
]


def test_mcp_endpoint_requires_valid_bearer_token(mcp_url):
    base = mcp_url.rsplit("/mcp", 1)[0]
    init_body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    with httpx.Client(timeout=10.0) as c:
        # No Authorization header
        r = c.post(mcp_url, json=init_body, headers=headers)
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "UNAUTHORIZED"
        assert "bearer" in r.headers.get("www-authenticate", "").lower()

        # Garbage token
        r = c.post(mcp_url, json=init_body, headers={**headers, "Authorization": "Bearer not-a-real-token"})
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "UNAUTHORIZED"

        # Non-bearer auth scheme
        r = c.post(mcp_url, json=init_body, headers={**headers, "Authorization": "Basic dXNlcjpwYXNz"})
        assert r.status_code == 401

        # Health + discovery endpoints are public
        h = c.get(f"{base}/health")
        assert h.status_code == 200 and h.json()["transport"] == "streamable-http"
        root = c.get(f"{base}/")
        assert root.status_code == 200 and root.json()["tools"] == EXPECTED_TOOLS
        assert c.get(f"{base}/other").status_code == 404


async def test_mcp_lists_exactly_the_eight_tools(eval_token, mcp_url):
    client = await SdkMcpClient.connect(mcp_url, eval_token("veg", [], "Bengaluru"))
    try:
        tools = await client.list_tools()
        assert [t["name"] for t in tools] == EXPECTED_TOOLS
        for t in tools:
            assert len(t["description"]) > 40, t["name"]
            schema = t["input_schema"]
            assert schema.get("type") == "object"
            assert isinstance(schema.get("properties"), dict)
        # Key parameter contracts
        by_name = {t["name"]: t["input_schema"] for t in tools}
        assert "dish_id" in by_name["add_to_cart"]["properties"]
        assert "confirmation_id" in by_name["place_order"]["properties"]
        assert "order_id" in by_name["track_order"]["properties"]
        assert "acknowledge_high_value" in by_name["place_order"]["properties"]
        assert "budget_cap" in by_name["add_to_cart"]["properties"]
    finally:
        await client.close()


async def test_mcp_search_menu_and_safety(eval_token, mcp_url):
    token = eval_token("veg", ["peanut"], "Bengaluru", budget=300)
    client = await SdkMcpClient.connect(mcp_url, token)
    try:
        res = await client.call_tool("search_restaurants", {"light": True, "max_total": 300, "max_eta_minutes": 30, "limit": 5})
        assert res["ok"] is True and res["is_error"] is False, res
        data = res["data"]
        assert data["returned"] >= 1 and data["total_eligible"] >= data["returned"]
        assert data["safety"]["diet"] == "veg" and data["safety"]["allergens"] == ["peanut"]
        for card in data["results"]:
            assert "peanut" not in card["allergens"]
            assert card["veg_type"] == "veg"
            assert card["total_for_one"] <= 300
            assert card["eta_minutes"] <= 30
            assert card["restaurant"]["is_open"] is True
        top = data["results"][0]
        assert data["restaurants"] and data["restaurants"][0]["matching_dishes"]

        # get_menu with the restaurant from the search result
        rid = top["restaurant"]["id"]
        menu = await client.call_tool("get_menu", {"restaurant_id": rid})
        assert menu["ok"] is True, menu
        md = menu["data"]
        assert md["restaurant"]["id"] == rid
        assert md["safe_dish_count"] == len(md["dishes"]) >= 1
        assert all("peanut" not in d["allergens"] and d["veg_type"] == "veg" for d in md["dishes"])
        assert all(d["safety"]["safe"] is True for d in md["dishes"])

        # Search for a restaurant by name
        by_name = await client.call_tool("search_restaurants", {"restaurant": "Spice House", "city": "Hyderabad", "limit": 4})
        assert by_name["ok"] is True
        assert by_name["data"]["total_restaurants_matching"] >= 1
        assert all("spice" in r["name"].lower() and "house" in r["name"].lower() for r in by_name["data"]["restaurants"])
        # Non-existent restaurant name returns no results, never a fabricated one.
        missing = await client.call_tool("search_restaurants", {"restaurant": "Spice House 7", "city": "Bengaluru"})
        assert missing["ok"] is True and missing["data"]["total_restaurants_matching"] == 0
        assert missing["data"]["returned"] == 0

        # Unknown restaurant id is a clean tool error
        nf = await client.call_tool("get_menu", {"restaurant_id": "R999"})
        assert nf["ok"] is False and nf["is_error"] is True
        assert nf["error"]["code"] == "RESTAURANT_NOT_FOUND"

        # Safety is enforced through the MCP layer too
        bad_allergen = await client.call_tool("add_to_cart", {"dish_id": "D0010", "quantity": 1})  # peanut lemon rice
        assert bad_allergen["ok"] is False and bad_allergen["error"]["code"] == "ALLERGEN_CONFLICT"
        bad_diet = await client.call_tool("add_to_cart", {"dish_id": "D0002", "quantity": 1})  # nonveg
        assert bad_diet["ok"] is False and bad_diet["error"]["code"] == "DIET_CONFLICT"
        closed = await client.call_tool("add_to_cart", {"dish_id": "D0305", "quantity": 1})  # Pani Puri, R013 (closed), safe for profile
        assert closed["ok"] is False and closed["error"]["code"] == "RESTAURANT_CLOSED"

        # Cart is still empty after the rejected adds
        cart = await client.call_tool("view_cart", {})
        assert cart["ok"] is True and cart["data"]["empty"] is True and cart["data"]["items"] == []
    finally:
        await client.close()


async def test_mcp_preview_place_track_cancel_flow_and_ownership(eval_token, mcp_url):
    token_a = eval_token("veg", [], "Bengaluru")
    token_b = eval_token("veg", [], "Bengaluru")
    a = await SdkMcpClient.connect(mcp_url, token_a)
    b = await SdkMcpClient.connect(mcp_url, token_b)
    try:
        # A adds D0008 Masala Dosa (veg, no allergens, Rs 286, prep 30) with a Rs 400 cap.
        add = await a.call_tool("add_to_cart", {"dish_id": "D0008", "quantity": 1, "budget_cap": 400})
        assert add["ok"] is True, add
        assert add["data"]["items"][0]["quantity"] == 1
        assert add["data"]["budget_cap"] == 400
        # B's cart is separate/empty.
        bcart = await b.call_tool("view_cart", {})
        assert bcart["ok"] is True and bcart["data"]["empty"] is True

        # Exceeding the budget cap through MCP is rejected without override_budget.
        over = await a.call_tool("add_to_cart", {"dish_id": "D0008", "quantity": 2, "mode": "set"})
        assert over["ok"] is False and over["error"]["code"] == "BUDGET_EXCEEDED"
        # With explicit consent it succeeds, but preview/place still need their ack flags.
        ov = await a.call_tool("add_to_cart", {"dish_id": "D0008", "quantity": 2, "mode": "set", "override_budget": True})
        assert ov["ok"] is True
        assert ov["data"]["budget"]["within_budget"] is False and ov["data"]["can_preview"] is False
        blocked_preview = await a.call_tool("preview_order", {})
        assert blocked_preview["ok"] is False and blocked_preview["error"]["code"] == "BUDGET_EXCEEDED"
        prev_over = await a.call_tool("preview_order", {"accept_budget_override": True})
        assert prev_over["ok"] is True
        po = prev_over["data"]
        assert po["budget"]["over_budget"] is True and po["budget"]["cap"] == 400
        no_ack = await a.call_tool("place_order", {"confirmation_id": po["confirmation_id"]})
        assert no_ack["ok"] is False and no_ack["error"]["code"] == "BUDGET_OVERRIDE_ACK_REQUIRED"
        order_over = await a.call_tool("place_order", {"confirmation_id": po["confirmation_id"], "acknowledge_budget_override": True})
        assert order_over["ok"] is True, order_over
        assert order_over["data"]["budget_overridden"] is True
        # Clean up: cancel that order right away (still PLACED/ACCEPTED).
        with SessionLocal() as s:
            o = s.get(Order, order_over["data"]["order_id"])
            o.placed_at = datetime.now(timezone.utc)
            o.status = "ACCEPTED"
            s.commit()
        cancelled_over = await a.call_tool("cancel_order", {"order_id": order_over["data"]["order_id"]})
        assert cancelled_over["ok"] is True and cancelled_over["data"]["status"] == "CANCELLED"

        # Now the standard flow: add one, preview, wrong user cannot place, owner places.
        cart = await a.call_tool("view_cart", {})
        assert cart["data"]["empty"] is True  # cleared by the previous order
        add2 = await a.call_tool("add_to_cart", {"dish_id": "D0008", "quantity": 1, "budget_cap": 400})
        assert add2["ok"] is True
        prev = await a.call_tool("preview_order", {})
        assert prev["ok"] is True, prev
        p = prev["data"]
        cid = p["confirmation_id"]
        assert cid.startswith("cfm_") and p["confirmation_required"] is True
        assert p["restaurant"]["id"] == "R001" and p["restaurant"]["is_accepting_orders"] is True
        assert p["high_value"] is False and p["budget"]["over_budget"] is False
        assert p["eta_minutes"] == p["delivery_estimate"]["eta_minutes"]

        # B cannot use A's confirmation and cannot see/touch A's cart.
        b_place = await b.call_tool("place_order", {"confirmation_id": cid})
        assert b_place["ok"] is False and b_place["error"]["code"] == "CONFIRMATION_NOT_FOUND"
        b_track = await b.call_tool("track_order", {"order_id": "TG-20260101-000000"})
        assert b_track["ok"] is False and b_track["error"]["code"] == "ORDER_NOT_FOUND"

        # Owner places the order.
        placed = await a.call_tool("place_order", {"confirmation_id": cid})
        assert placed["ok"] is True, placed
        o = placed["data"]
        assert o["status"] == "PLACED" and o["order_number"].startswith("TG-")
        assert o["confirmation_id"] == cid
        assert o["totals"]["total"] == p["totals"]["total"]
        assert o["can_cancel"] is True and o["tracking"]["is_terminal"] is False
        assert o["status_label"] == "Order placed"

        # The confirmation is single-use.
        reuse = await a.call_tool("place_order", {"confirmation_id": cid})
        assert reuse["ok"] is False and reuse["error"]["code"] == "CONFIRMATION_ALREADY_USED"
        # Cart cleared after placing.
        assert (await a.call_tool("view_cart", {}))["data"]["empty"] is True

        # Track by order number and by id; B still cannot track it.
        t1 = await a.call_tool("track_order", {"order_id": o["order_number"]})
        t2 = await a.call_tool("track_order", {"order_id": o["order_id"]})
        assert t1["ok"] and t2["ok"]
        assert t1["data"]["order_id"] == t2["data"]["order_id"] == o["order_id"]
        assert t1["data"]["timeline"][0]["status"] == "PLACED"
        assert t1["data"]["lifecycle"] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        b_track2 = await b.call_tool("track_order", {"order_id": o["order_number"]})
        assert b_track2["ok"] is False and b_track2["error"]["code"] == "ORDER_NOT_FOUND"

        # Manufacturer: the order is real in the DB for A only.
        with SessionLocal() as s:
            row = s.get(Order, o["order_id"])
            assert row is not None and row.confirmation_id == cid

        # Pin the simulator clock so the cancellation assertion is not racy, then cancel.
        with SessionLocal() as s:
            row = s.get(Order, o["order_id"])
            row.placed_at = datetime.now(timezone.utc)
            row.status = "ACCEPTED"
            s.commit()
        cancelled = await a.call_tool("cancel_order", {"order_id": o["order_number"], "reason": "test cancel"})
        assert cancelled["ok"] is True, cancelled
        cd = cancelled["data"]
        assert cd["status"] == "CANCELLED" and cd["cancelled"] is True
        assert cd["tracking"]["is_terminal"] is True and cd["can_cancel"] is False
        assert cd["cancel_reason"] == "test cancel"
        # Second cancel is rejected; B cannot cancel A's order either.
        again = await a.call_tool("cancel_order", {"order_id": o["order_id"]})
        assert again["ok"] is False and again["error"]["code"] == "ORDER_NOT_CANCELLABLE"
        b_cancel = await b.call_tool("cancel_order", {"order_id": o["order_id"]})
        assert b_cancel["ok"] is False and b_cancel["error"]["code"] == "ORDER_NOT_FOUND"
    finally:
        await a.close()
        await b.close()


async def test_mcp_confirmation_expiry_and_high_value_ack(eval_token, mcp_url):
    token = eval_token("veg", [], "Bengaluru")
    client = await SdkMcpClient.connect(mcp_url, token)
    try:
        # High-value: 6 x D0001 (Rs 343) -> total above Rs 2000.
        add = await client.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 6})
        assert add["ok"] is True, add
        prev = await client.call_tool("preview_order", {"delivery_instructions": "Gate code 42"})
        assert prev["ok"] is True, prev
        p = prev["data"]
        assert p["total"] > 2000 and p["high_value"] is True and p["requires_high_value_confirmation"] is True
        assert p["delivery_instructions"] == "Gate code 42"
        cid = p["confirmation_id"]

        first = await client.call_tool("place_order", {"confirmation_id": cid})
        assert first["ok"] is False and first["error"]["code"] == "HIGH_VALUE_ACK_REQUIRED"
        second = await client.call_tool("place_order", {"confirmation_id": cid, "acknowledge_high_value": True})
        assert second["ok"] is True, second
        order = second["data"]
        assert order["high_value"] is True and order["totals"]["total"] == p["total"]
        assert order["delivery_instructions"] == "Gate code 42"

        # Expired confirmation: preview, expire in DB, place is refused.
        add2 = await client.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
        assert add2["ok"] is True, add2
        p2 = (await client.call_tool("preview_order", {}))["data"]
        cid2 = p2["confirmation_id"]
        with SessionLocal() as s:
            conf = s.get(Confirmation, cid2)
            assert conf is not None and conf.status == "active"
            conf.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
            s.commit()
        expired = await client.call_tool("place_order", {"confirmation_id": cid2})
        assert expired["ok"] is False and expired["error"]["code"] == "CONFIRMATION_EXPIRED"
        with SessionLocal() as s:
            assert s.get(Confirmation, cid2).status == "expired"

        # Fake confirmation id -> CONFIRMATION_NOT_FOUND.
        fake = await client.call_tool("place_order", {"confirmation_id": "cfm_this_does_not_exist_at_all"})
        assert fake["ok"] is False and fake["error"]["code"] == "CONFIRMATION_NOT_FOUND"

        # Fresh preview supersedes the stale one and places cleanly.
        p3 = await client.call_tool("preview_order", {})
        assert p3["ok"] is True, p3
        ok = await client.call_tool("place_order", {"confirmation_id": p3["data"]["confirmation_id"]})
        assert ok["is_error"] is False and ok["ok"] is True
        assert ok["data"]["high_value"] is False
    finally:
        await client.close()


async def test_mcp_cart_validation_errors(eval_token, mcp_url):
    token = eval_token("veg", ["peanut"], "Bengaluru")
    client = await SdkMcpClient.connect(mcp_url, token)
    try:
        # Missing dish
        nf = await client.call_tool("add_to_cart", {"dish_id": "D9999", "quantity": 1})
        assert nf["ok"] is False and nf["error"]["code"] == "DISH_NOT_FOUND"
        # Empty cart preview
        empty = await client.call_tool("preview_order", {})
        assert empty["ok"] is False and empty["error"]["code"] == "EMPTY_CART"

        # Add a safe dish with budget cap 300 -> 1 x D0001 (343) exceeds 300 straight away.
        over = await client.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1, "budget_cap": 300})
        assert over["ok"] is False and over["error"]["code"] == "BUDGET_EXCEEDED"
        # Add safe dish without cap
        ok = await client.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
        assert ok["ok"] is True
        # Different restaurant needs explicit replace_existing
        mismatch = await client.call_tool("add_to_cart", {"dish_id": "D0153", "quantity": 1})
        assert mismatch["ok"] is False and mismatch["error"]["code"] == "CART_RESTAURANT_MISMATCH"
        replaced = await client.call_tool("add_to_cart", {"dish_id": "D0153", "quantity": 1, "replace_existing": True})
        assert replaced["ok"] is True, replaced
        assert [i["dish_id"] for i in replaced["data"]["items"]] == ["D0153"]
        # Remove item via mode=remove; removing again is CART_ITEM_NOT_FOUND.
        rm = await client.call_tool("add_to_cart", {"dish_id": "D0153", "mode": "remove"})
        assert rm["ok"] is True and rm["data"]["action"] == "removed" and rm["data"]["items"] == []
        empty_cart = await client.call_tool("view_cart", {})
        assert empty_cart["ok"] is True and empty_cart["data"]["empty"] is True
        rm2 = await client.call_tool("add_to_cart", {"dish_id": "D0153", "mode": "remove"})
        assert rm2["ok"] is False and rm2["error"]["code"] == "CART_ITEM_NOT_FOUND"
    finally:
        await client.close()
