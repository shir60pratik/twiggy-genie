"""Authentication, eval-token isolation, cart ownership and order isolation."""
from __future__ import annotations

import uuid

import httpx
import pytest

from tests.helpers import add_to_cart, api_get, api_post, cancel_order, err_code, place, preview, quick_order


def test_eval_token_returns_only_token_and_fresh_isolated_user(api_url, client):
    r1 = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 300})
    r2 = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 300})
    assert r1.status_code == 200 and r2.status_code == 200
    assert set(r1.json().keys()) == {"token"}
    assert set(r2.json().keys()) == {"token"}
    t1, t2 = r1.json()["token"], r2.json()["token"]
    assert t1 != t2

    me1 = api_get(client, t1, "/api/auth/me")
    me2 = api_get(client, t2, "/api/auth/me")
    assert me1.status_code == 200 and me2.status_code == 200
    u1, u2 = me1.json(), me2.json()
    assert u1["id"] != u2["id"]
    assert u1["email"] != u2["email"]
    assert u1["is_eval"] is True and u2["is_eval"] is True
    assert u1["profile"] == {
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Pune",
        "budget": 300.0,
        "spice_preference": None,
        "favourite_cuisines": [],
    }
    assert len(u1["addresses"]) == 1 and u1["addresses"][0]["is_default"] is True

    # Eval token is a normal user token: works for every protected endpoint.
    assert api_get(client, t1, "/api/cart").status_code == 200
    assert api_get(client, t1, "/api/discovery").status_code == 200
    assert api_get(client, t2, "/api/orders").json()["orders"] == []


def test_eval_token_validation(client):
    bad_payloads = [
        {"diet": "keto", "allergens": [], "city": "Pune"},
        {"diet": "veg", "allergens": [], "city": "Atlantis"},
        {"diet": "veg", "allergens": [], "city": "Pune", "budget": -5},
        {"diet": "veg", "allergens": []},
    ]
    for payload in bad_payloads:
        r = client.post("/api/eval/token", json=payload)
        assert r.status_code == 422, f"{payload} -> {r.status_code} {r.text[:200]}"
        assert r.json()["error"]["code"] in ("VALIDATION_ERROR", "INVALID_CITY")


def test_protected_endpoints_require_valid_bearer(client, api_url):
    for path in ("/api/auth/me", "/api/cart", "/api/orders", "/api/restaurants", "/api/dishes/search", "/api/genie/suggestions"):
        r = client.get(path)
        assert r.status_code == 401, path
        assert r.json()["error"]["code"] == "UNAUTHORIZED"
        r = client.get(path, headers={"Authorization": "Bearer not.a.jwt"})
        assert r.status_code == 401, path
        assert r.json()["error"]["code"] == "UNAUTHORIZED"

    # Chat SSE also rejects unauthenticated requests.
    r = client.post("/api/genie/chat", json={"message": "hi"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHORIZED"


def test_register_login_and_profile_roundtrip(client):
    email = f"user-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post(
        "/api/auth/register",
        json={"name": "Asha Rao", "email": email, "password": "StrongPass123", "city": "Mumbai", "diet": "jain", "allergens": ["nuts"], "budget": 450},
    )
    assert r.status_code == 201, r.text[:300]
    body = r.json()
    assert body["token_type"] == "bearer" and body["token"]
    assert body["user"]["email"] == email
    assert body["user"]["profile"]["diet"] == "jain"
    assert body["user"]["profile"]["allergens"] == ["tree_nut"]  # normalized alias
    assert body["user"]["profile"]["budget"] == 450.0
    token = body["token"]

    # Duplicate email rejected
    dup = client.post("/api/auth/register", json={"name": "Asha", "email": email, "password": "StrongPass123"})
    assert dup.status_code == 409 and err_code(dup) == "EMAIL_TAKEN"

    # Weak password rejected by schema
    weak = client.post("/api/auth/register", json={"name": "Weak", "email": f"w-{uuid.uuid4().hex[:6]}@example.com", "password": "password"})
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "VALIDATION_ERROR"

    # Wrong password / unknown email
    bad = client.post("/api/auth/login", json={"email": email, "password": "WrongPass123"})
    assert bad.status_code == 401 and err_code(bad) == "INVALID_CREDENTIALS"
    assert bad.headers.get("www-authenticate") == "Bearer"
    unknown = client.post("/api/auth/login", json={"email": f"nobody-{uuid.uuid4().hex[:6]}@example.com", "password": "WrongPass123"})
    assert unknown.status_code == 401 and err_code(unknown) == "INVALID_CREDENTIALS"

    # Correct login works
    good = client.post("/api/auth/login", json={"email": email, "password": "StrongPass123"})
    assert good.status_code == 200 and good.json()["user"]["id"] == body["user"]["id"]

    # Profile update: change diet + clear budget
    upd = client.patch("/api/users/me", headers={"Authorization": f"Bearer {token}"}, json={"diet": "veg", "clear_budget": True, "spice_preference": 3})
    assert upd.status_code == 200
    assert upd.json()["profile"]["diet"] == "veg"
    assert upd.json()["profile"]["budget"] is None
    assert upd.json()["profile"]["spice_preference"] == 3


def test_cart_ownership_between_users(client, eval_token):
    t_a = eval_token("veg", [], "Bengaluru")
    t_b = eval_token("veg", [], "Bengaluru")

    # A adds a dish
    r = add_to_cart(client, t_a, "D0001", 2)
    assert r.status_code == 200, r.text[:300]
    assert [i["dish_id"] for i in r.json()["items"]] == ["D0001"]
    assert r.json()["items"][0]["quantity"] == 2

    # B's cart is untouched and empty
    cb = api_get(client, t_b, "/api/cart").json()
    assert cb["items"] == [] and cb["restaurant"] is None and cb["can_preview"] is False

    # B cannot remove A's item: DELETE hits B's own (empty) cart, so A keeps the item.
    rm = client.request("DELETE", "/api/cart/items/D0001", headers={"Authorization": f"Bearer {t_b}"})
    assert rm.status_code == 404 and err_code(rm) == "CART_ITEM_NOT_FOUND"
    assert api_get(client, t_a, "/api/cart").json()["items"][0]["quantity"] == 2

    # B's PATCH only ever writes to B's own cart; A's cart is untouched.
    patch = client.patch("/api/cart/items/D0001", headers={"Authorization": f"Bearer {t_b}"}, json={"quantity": 5})
    assert patch.status_code == 200
    assert patch.json()["items"][0]["quantity"] == 5
    assert api_get(client, t_b, "/api/cart").json()["items"][0]["quantity"] == 5
    ca = api_get(client, t_a, "/api/cart").json()
    assert len(ca["items"]) == 1 and ca["items"][0]["quantity"] == 2

    # B clearing their own cart does not touch A's cart
    clr = client.delete("/api/cart", headers={"Authorization": f"Bearer {t_b}"})
    assert clr.status_code == 200 and clr.json()["items"] == []
    assert api_get(client, t_a, "/api/cart").json()["items"][0]["quantity"] == 2

    # Preview/place by B cannot see or consume A's cart/confirmation
    p_a = preview(client, t_a)
    assert p_a.status_code == 200
    cid_a = p_a.json()["confirmation_id"]
    assert preview(client, t_b).status_code == 409
    assert err_code(preview(client, t_b)) == "EMPTY_CART"
    stolen = place(client, t_b, cid_a)
    assert stolen.status_code == 404 and err_code(stolen) == "CONFIRMATION_NOT_FOUND"

    # B's list of orders doesn't include A's orders (and A can actually place)
    o = place(client, t_a, cid_a)
    assert o.status_code == 201
    order = o.json()
    assert api_get(client, t_b, "/api/orders").json()["orders"] == []
    assert api_get(client, t_b, f"/api/orders/{order['order_id']}").status_code == 404
    assert err_code(api_get(client, t_b, f"/api/orders/{order['order_id']}")) == "ORDER_NOT_FOUND"
    assert cancel_order(client, t_b, order["order_id"]).status_code == 404
    # B cannot subscribe to A's order SSE stream
    sse = client.get(f"/api/orders/{order['order_id']}/events", headers={"Authorization": f"Bearer {t_b}"})
    assert sse.status_code == 404


def test_error_envelope_shape_and_unknown_routes(client, eval_token):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert set(r.json().keys()) == {"error"}
    assert set(r.json()["error"].keys()) == {"code", "message", "details"}

    t = eval_token()
    r = add_to_cart(client, t, "D9999")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "DISH_NOT_FOUND"
    assert set(r.json()["error"].keys()) == {"code", "message", "details"}

    r = client.post("/api/genie/chat", headers={"Authorization": f"Bearer {t}"}, json={"message": "   "})
    assert r.status_code == 422 and err_code(r) == "EMPTY_MESSAGE"


def test_health_endpoints(client, api_url, mcp_url):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["database"] == "up"
    assert h["llm_engine"]["engine"] == "local"  # tests force LLM_PROVIDER=local
    mcp_health = httpx.get(mcp_url.replace("/mcp", "/health"), timeout=5).json()
    assert mcp_health["status"] == "ok" and mcp_health["endpoint"] == "/mcp"
