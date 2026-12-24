"""End-to-end Genie agent chat tests over the SSE endpoint (/api/genie/chat).

The local deterministic planner is forced in tests. Every tool call the agent makes travels
through the real MCP server and REST backend, so these tests also exercise the full loop:
browser-facing SSE -> agent orchestrator -> MCP -> FastAPI -> PostgreSQL.
"""
from __future__ import annotations

import json

import httpx

from tests.helpers import add_to_cart, api_get, api_post, chat, err_code


def test_chat_streams_expected_sse_event_sequence_and_persists_conversation(eval_token, api_url):
    token = eval_token("veg", ["peanut"], "Bengaluru", budget=300)
    r = chat(api_url, token, "order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian")
    names = r["event_names"]
    assert names[0] == "meta" and names[-1] == "done", names
    assert r["by"]["meta"][0]["engine"] == "local"
    assert r["by"]["meta"][0]["conversation_id"] == r["conversation_id"]
    assert len(r["by"].get("token", [])) >= 1, "response should be streamed token-by-token"
    assert r["text"].strip() != ""
    assert len(r["by"].get("tool_start", [])) >= 2
    assert len(r["by"].get("tool_end", [])) == len(r["by"].get("tool_start", []))
    for start, end in zip(r["by"]["tool_start"], r["by"].get("tool_end", [])):
        assert start["id"] == end["id"]
        assert start["tool"] == end["tool"]
        assert isinstance(end["ok"], bool) and isinstance(end["ms"], (int, float))
    assert r["done"]["message"].strip() != ""
    assert isinstance(r["done"]["tool_trace"], list) and len(r["done"]["tool_trace"]) >= 2

    # Cards returned by the search must already be safety-filtered (backend, not LLM).
    assert r["cards"] is not None, "expected recommendation cards for a search request"
    items = r["cards"]["items"]
    assert len(items) >= 1
    for card in items:
        assert card["veg_type"] == "veg"
        assert "peanut" not in card["allergens"]
        assert card["total_for_one"] <= 300
        assert card["eta_minutes"] <= 30
        assert card["restaurant"]["is_open"] is True
    # Safety-first tool order: search_restaurants before any cart mutation; no order placed.
    tools = [c["tool"] for c in r["tool_calls"]]
    assert tools[0] == "search_restaurants"
    assert "place_order" not in tools
    assert r["order"] is None

    # Conversation and both messages are persisted for reload.
    got = api_get(httpx.Client(base_url=api_url), token, f"/api/genie/conversations/{r['conversation_id']}")
    assert got.status_code == 200
    body = got.json()
    roles = [m["role"] for m in body["messages"]]
    assert roles == ["user", "assistant"]
    assert body["messages"][0]["content"].startswith("order something spicy under 300")
    assert body["messages"][1]["content"] == r["done"]["message"]
    assert len(body["messages"][1]["tool_trace"]) >= 2
    assert len(body["messages"][1]["cards"]) >= 1

    # Conversation list + suggestions + status endpoints
    listed = api_get(httpx.Client(base_url=api_url), token, "/api/genie/conversations").json()["conversations"]
    assert any(c["id"] == r["conversation_id"] for c in listed)
    sugg = api_get(httpx.Client(base_url=api_url), token, "/api/genie/suggestions").json()
    assert sugg["city"] == "Bengaluru" and len(sugg["suggestions"]) >= 4
    status = api_get(httpx.Client(base_url=api_url), token, "/api/genie/status").json()
    assert status["engine"] == "local" and len(status["tools"]) == 8


def test_multiturn_preview_question_pending_then_confirm_places_order(eval_token, api_url):
    token = eval_token("veg", [], "Pune")
    r1 = chat(api_url, token, "Order from Chaat Point 23, whatever they recommend")
    conv = r1["conversation_id"]
    assert r1["order"] is None, "no order may be placed before explicit confirmation"
    assert r1["preview"] is not None, "agent should prepare a preview and ask for confirmation"
    p = r1["preview"]
    cid = p["confirmation_id"]
    assert cid.startswith("cfm_") and p["confirmation_required"] is True
    assert p["budget"]["over_budget"] is False and p["high_value"] is False
    assert p["restaurant"]["id"] == "R023"
    tools = [t["tool"] for t in r1["tool_trace"] if t.get("ok")]
    assert "preview_order" in tools and "place_order" not in tools
    assert "yes" in r1["text"].lower()  # asks the user to confirm

    # A question about the preview is NOT a confirmation: pending stays, no order.
    r2 = chat(api_url, token, "what is the ETA and total?", conv)
    assert r2["order"] is None
    assert "place_order" not in [t["tool"] for t in r2["tool_trace"] if t.get("ok")]
    assert str(p["eta_minutes"]) in r2["text"] or "eta" in r2["text"].lower()

    # Explicit yes now places the order using the preview's confirmation ID.
    r3 = chat(api_url, token, "yes", conv)
    assert r3["order"] is not None, f"expected order after explicit yes; text={r3['text']!r}"
    o = r3["order"]
    assert o["confirmation_id"] == cid
    assert o["status"] == "PLACED"
    assert o["restaurant"]["id"] == "R023"
    assert o["totals"]["total"] == p["totals"]["total"]
    assert "place_order" in [t["tool"] for t in r3["tool_trace"] if t.get("ok")]
    # A tracking/order payload was emitted for the live UI.
    assert r3["by"].get("order") and r3["by"]["order"][-1]["order_id"] == o["order_id"]

    # The persisted conversation state no longer has a pending confirmation.
    with httpx.Client(base_url=api_url, timeout=20) as c:
        got = c.get(f"/api/genie/conversations/{conv}", headers={"Authorization": f"Bearer {token}"}).json()
    assert got["pending_confirmation"] is False
    assert len(got["messages"]) == 6  # 3 user + 3 assistant turns


def test_multiturn_track_and_cancel_order_via_chat(eval_token, api_url):
    token = eval_token("veg", [], "Pune")
    r1 = chat(api_url, token, "Order from Chaat Point 23, whatever they recommend")
    conv = r1["conversation_id"]
    r2 = chat(api_url, token, "yes", conv)
    order = r2["order"]
    assert order is not None

    # Track
    r3 = chat(api_url, token, "track my order", conv)
    assert r3["tracking"] is not None
    tracked = r3["tracking"]["order"]
    assert tracked["order_number"] == order["order_number"]
    assert "track_order" in [t["tool"] for t in r3["tool_trace"] if t.get("ok")]
    assert order["order_number"] in r3["text"]

    # Cancel (as long as still PLACED/ACCEPTED)
    r4 = chat(api_url, token, "cancel my order", conv)
    assert "cancel_order" in [t["tool"] for t in r4["tool_trace"]]
    last_trace = [t for t in r4["tool_trace"] if t["tool"] == "cancel_order"][-1]
    if last_trace.get("ok"):
        # A successful cancel emits an `order` event with the updated (CANCELLED) order.
        cancelled = r4["order"] or ((r4["tracking"] or {}).get("order"))
        assert cancelled is not None
        assert cancelled["status"] == "CANCELLED"
        assert cancelled["order_number"] == order["order_number"]
        assert "cancel" in r4["text"].lower()
    else:
        # If the simulator moved the order past ACCEPTED (PREPARING) cancellation is correctly refused.
        assert (last_trace.get("error") or {}).get("code") == "ORDER_NOT_CANCELLABLE"
        assert "prepar" in r4["text"].lower() or "cannot" in r4["text"].lower() or "can't" in r4["text"].lower()


def test_multiturn_budget_consent_flow_in_chat(eval_token, api_url):
    token = eval_token("veg", ["peanut"], "Bengaluru", budget=300)
    conv = None
    r1 = chat(api_url, token, "order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian")
    conv = r1["conversation_id"]
    assert r1["order"] is None
    assert r1["cards"] is not None and len(r1["cards"]["items"]) >= 1
    for card in r1["cards"]["items"]:
        assert card["veg_type"] == "veg" and "peanut" not in card["allergens"]
        assert card["total_for_one"] <= 300 and card["eta_minutes"] <= 30

    # Increase quantity to 3 -> above the Rs 300 cap -> the backend refuses and the agent asks for consent.
    r2 = chat(api_url, token, "make it three", conv)
    assert r2["order"] is None and r2["preview"] is None
    # The over-budget change was refused, so the cart still holds exactly one of the pick.
    assert r2["cart"] is not None and len(r2["cart"]["items"]) == 1 and r2["cart"]["items"][0]["quantity"] == 1
    assert "budget" in r2["text"].lower() and "300" in r2["text"]
    budget_errs = [t for t in r2["tool_trace"] if t.get("tool") == "add_to_cart" and not t.get("ok")]
    assert any((t.get("error") or {}).get("code") == "BUDGET_EXCEEDED" for t in budget_errs)

    # Consent -> agent overrides the cap for the cart and prepares an over-budget preview (still no order).
    r3 = chat(api_url, token, "yes", conv)
    assert r3["order"] is None
    assert r3["preview"] is not None, f"expected preview after consent; text={r3['text']!r}"
    prev = r3["preview"]
    assert prev["budget"]["over_budget"] is True
    assert prev["budget"]["cap"] == 300 and prev["totals"]["total"] > 300
    assert prev["items"][0]["quantity"] == 3
    assert prev["budget"]["requires_budget_override_ack"] is True

    # Explicit confirmation places the order with the budget override acknowledgement recorded by the runtime.
    r4 = chat(api_url, token, "yes", conv)
    assert r4["order"] is not None, f"expected order after confirming over-budget preview; text={r4['text']!r}"
    o = r4["order"]
    assert o["confirmation_id"] == prev["confirmation_id"]
    assert o["budget_overridden"] is True and o["budget_cap"] == 300.0
    assert o["totals"]["total"] == prev["totals"]["total"] > 300
    # The runtime (not the model) set the acknowledgement flag on the tool call.
    place_calls = [c for c in r4["tool_calls"] if c["tool"] == "place_order"]
    assert place_calls and place_calls[-1]["args"].get("acknowledge_budget_override") is True
    assert place_calls[-1]["args"].get("confirmation_id") == prev["confirmation_id"]


def test_high_value_order_requires_two_explicit_confirmations_in_chat(eval_token, api_url):
    token = eval_token("veg", [], "Bengaluru")
    # Seed the cart with 6 dosas (Rs 343 each -> total above Rs 2000) through the REST API.
    add = add_to_cart(httpx.Client(base_url=api_url, timeout=20), token, "D0001", 6)
    assert add.status_code == 200

    r1 = chat(api_url, token, "checkout")
    conv = r1["conversation_id"]
    assert r1["order"] is None
    assert r1["preview"] is not None, f"expected preview; text={r1['text']!r}"
    p = r1["preview"]
    assert p["high_value"] is True and p["totals"]["total"] > 2000
    cid = p["confirmation_id"]
    assert "second" in r1["text"].lower() or "confirm" in r1["text"].lower()

    # First "yes" is counted, but above Rs 2000 needs the second explicit confirmation: no order yet.
    r2 = chat(api_url, token, "yes", conv)
    assert r2["order"] is None, "high-value order must not be placed after only one confirmation"
    assert not any(t["tool"] == "place_order" and t.get("ok") for t in r2["tool_trace"])
    assert "2000" in r2["text"] or "2,000" in r2["text"] or "double" in r2["text"].lower()
    assert "yes" in r2["text"].lower()

    # Second explicit confirmation places the order with acknowledge_high_value set by the runtime.
    r3 = chat(api_url, token, "yes, I confirm", conv)
    assert r3["order"] is not None, f"expected order after second confirmation; text={r3['text']!r}"
    o = r3["order"]
    assert o["confirmation_id"] == cid
    assert o["high_value"] is True and o["totals"]["total"] == p["totals"]["total"] > 2000
    place_calls = [c for c in r3["tool_calls"] if c["tool"] == "place_order"]
    assert place_calls and place_calls[-1]["args"].get("acknowledge_high_value") is True


def test_hinglish_request_sets_quantity_and_is_understood(eval_token, api_url):
    token = eval_token("veg", [], "Pune")
    r = chat(api_url, token, "mujhe paneer butter masala chahiye do plate")
    assert r["cart"] is not None, f"expected cart update; text={r['text']!r}"
    items = r["cart"]["items"]
    assert len(items) == 1
    assert "Paneer Butter Masala" in items[0]["name"]
    assert items[0]["quantity"] == 2
    assert r["order"] is None  # nothing ordered without preview + confirmation


def test_clarifying_question_for_vague_request(eval_token, api_url):
    token = eval_token("veg", [], "Delhi")
    r = chat(api_url, token, "something nice")
    assert r["order"] is None and r["cards"] is None
    assert "?" in r["text"], "vague request should trigger a clarifying question"
    assert not any(t["tool"] == "search_restaurants" for t in r["tool_trace"] if t.get("ok")), "should ask before searching"


def test_conversation_crud_and_isolation_between_users(eval_token, api_url):
    token_a = eval_token("veg", [], "Bengaluru")
    token_b = eval_token("veg", [], "Bengaluru")
    with httpx.Client(base_url=api_url, timeout=30) as c:
        r = chat(api_url, token_a, "hello")
        conv = r["conversation_id"]
        assert conv
        r1 = c.get(f"/api/genie/conversations/{conv}", headers={"Authorization": f"Bearer {token_b}"})
        assert r1.status_code == 404
        r2 = c.patch(f"/api/genie/conversations/{conv}", headers={"Authorization": f"Bearer {token_b}"}, json={"title": "hacked"})
        assert r2.status_code == 404
        r3 = c.delete(f"/api/genie/conversations/{conv}", headers={"Authorization": f"Bearer {token_b}"})
        assert r3.status_code == 404
        assert all(x["id"] != conv for x in c.get("/api/genie/conversations", headers={"Authorization": f"Bearer {token_b}"}).json()["conversations"])
        # Owner can rename + create + delete
        ren = c.patch(f"/api/genie/conversations/{conv}", headers={"Authorization": f"Bearer {token_a}"}, json={"title": "Lunch ideas"})
        assert ren.status_code == 200 and ren.json()["conversation"]["title"] == "Lunch ideas"
        created = c.post("/api/genie/conversations", headers={"Authorization": f"Bearer {token_a}"}, json={"title": "Second chat"})
        assert created.status_code == 201
        cid2 = created.json()["conversation"]["id"]
        dele = c.delete(f"/api/genie/conversations/{cid2}", headers={"Authorization": f"Bearer {token_a}"})
        assert dele.status_code == 200 and dele.json()["ok"] is True
        assert c.get(f"/api/genie/conversations/{cid2}", headers={"Authorization": f"Bearer {token_a}"}).status_code == 404
        # Reject malformed conversation body / missing conversation
        assert c.post("/api/genie/chat", headers={"Authorization": f"Bearer {token_a}"}, json={"message": ""}).status_code == 422
        # Chat with an unknown conversation id is rejected cleanly (no cross-conversation leakage).
        unknown = c.post(
            "/api/genie/chat",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"conversation_id": "00000000-0000-0000-0000-000000000000", "message": "hello"},
        )
        assert unknown.status_code == 404 and err_code(unknown) == "CONVERSATION_NOT_FOUND"
