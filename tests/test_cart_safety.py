"""Food Safety Shield enforcement at the cart, search and menu APIs + restaurant rules."""
from __future__ import annotations

import httpx

from app.database import SessionLocal
from app.models import Restaurant
from tests.helpers import add_to_cart, api_get, api_post, err_code, preview


# Dataset fixtures (verified against the imported catalog):
#   D0010 Lemon Rice  - veg, jain-friendly, contains peanut (R001, Bengaluru, open)
#   D0002 Chettinad Chicken - nonveg, no allergens (R001, Bengaluru, open)
#   D0159 Chocolate Brownie - egg, contains egg/gluten/dairy (R007, Bengaluru, open)
#   D0157 Gulab Jamun - veg, NOT jain-friendly, dairy+gluten (R007, Bengaluru, open)
#   D0009 Rava Upma   - veg, jain-friendly, gluten+tree_nut (R001, open)
#   D0301 Dabeli      - R013 (closed)
D_PEANUT = "D0010"
D_NONVEG = "D0002"
D_EGG = "D0159"
D_VEG_NOT_JAIN = "D0157"
D_JAIN = "D0009"
D_CLOSED = "D0301"


def test_allergen_rejection_on_add_to_cart(client, eval_token, db):
    token = eval_token("veg", ["peanut"], "Bengaluru")
    r = add_to_cart(client, token, D_PEANUT, 1)
    assert r.status_code == 409
    body = r.json()["error"]
    assert body["code"] == "ALLERGEN_CONFLICT"
    assert "peanut" in body["message"].lower()
    assert body["details"]["matched_allergens"] == ["peanut"]
    assert body["details"]["dish_id"] == D_PEANUT

    # Nothing was added.
    cart = api_get(client, token, "/api/cart").json()
    assert cart["items"] == []

    # Audit trail recorded the rejection.
    from sqlalchemy import select
    from app.models import AuditLog, User

    with SessionLocal() as s:
        u = s.scalar(select(User).where(User.profile.has(allergens=["peanut"])))
        logs = s.scalars(select(AuditLog).where(AuditLog.action == "cart.add_rejected").order_by(AuditLog.created_at.desc()).limit(5)).all()
        assert any((l.details or {}).get("code") == "ALLERGEN_CONFLICT" for l in logs)
        assert u is not None


def test_allergen_rejection_alias_and_extra_search_allergen(client, eval_token):
    # "groundnut" normalised to peanut
    token = eval_token("veg", ["groundnut"], "Bengaluru")
    r = add_to_cart(client, token, D_PEANUT, 1)
    assert r.status_code == 409 and err_code(r) == "ALLERGEN_CONFLICT"

    # An allergen passed only to search (not on the profile) is enforced for the search query.
    token2 = eval_token("veg", [], "Bengaluru")
    res = api_get(client, token2, "/api/dishes/search", q="lemon rice", exclude_allergens="peanut", limit=12).json()
    assert res["ok"] is True
    for card in res["results"]:
        assert "peanut" not in card["allergens"]
    # Peanut-containing lemon rice appears in blocked_matches with the reason code.
    blocked_codes = [c for b in res["blocked_matches"] for c in b["codes"]]
    assert "ALLERGEN_CONFLICT" in blocked_codes

    # The same dish can be added by the user without the peanut allergy.
    ok = add_to_cart(client, token2, D_PEANUT, 1)
    assert ok.status_code == 200 and ok.json()["items"][0]["dish_id"] == D_PEANUT


def test_diet_rejection_veg_eggetarian_nonveg(client, eval_token):
    veg = eval_token("veg", [], "Bengaluru")
    r = add_to_cart(client, veg, D_NONVEG, 1)
    assert r.status_code == 409 and err_code(r) == "DIET_CONFLICT"
    r = add_to_cart(client, veg, D_EGG, 1)
    assert r.status_code == 409 and err_code(r) == "DIET_CONFLICT"
    # Veg dish is allowed, and set/update also re-validates? increasing an existing safe dish stays safe.
    r = add_to_cart(client, veg, D_JAIN, 1)
    assert r.status_code == 200, r.text[:300]

    egg = eval_token("eggetarian", [], "Bengaluru")
    assert add_to_cart(client, egg, D_NONVEG, 1).status_code == 409
    r = add_to_cart(client, egg, D_EGG, 1)
    assert r.status_code == 200, r.text[:300]

    nonveg = eval_token("nonveg", [], "Bengaluru")
    assert add_to_cart(client, nonveg, D_NONVEG, 1).status_code == 200
    cart = add_to_cart(client, nonveg, D_EGG, 1, replace_existing=True)
    assert cart.status_code == 200 and [i["dish_id"] for i in cart.json()["items"]] == [D_EGG]


def test_jain_rejects_non_jain_veg_and_allows_jain_friendly(client, eval_token):
    jain = eval_token("jain", ["gluten"], "Bengaluru")
    r = add_to_cart(client, jain, D_VEG_NOT_JAIN, 1)  # veg but dairy/gluten; allergen conflict takes precedence
    assert r.status_code == 409
    assert err_code(r) in ("ALLERGEN_CONFLICT", "DIET_CONFLICT")

    jain_plain = eval_token("jain", [], "Bengaluru")
    r = add_to_cart(client, jain_plain, D_VEG_NOT_JAIN, 1)
    assert r.status_code == 409 and err_code(r) == "DIET_CONFLICT"
    assert "jain" in r.json()["error"]["message"].lower()

    # D0009 is Jain-friendly but contains gluten, so it is blocked for the gluten-allergic jain user
    r = add_to_cart(client, jain, D_JAIN, 1)
    assert r.status_code == 409 and err_code(r) == "ALLERGEN_CONFLICT"

    # A Jain-friendly dish with no allergen conflict is allowed.
    ok = add_to_cart(client, jain_plain, D_PEANUT, 1)  # Lemon Rice: veg + jain_friendly + no stated allergens
    assert ok.status_code == 200, ok.text[:300]

    # Search results for a Jain user only contain jain_friendly veg dishes.
    res = api_get(client, jain_plain, "/api/dishes/search", limit=12).json()
    assert res["results"], "expected jain-friendly dishes in Bengaluru"
    assert all(c["jain_friendly"] is True and c["veg_type"] == "veg" for c in res["results"])
    # Non-Jain veg dishes (e.g. Gulab Jamun) are excluded for a Jain user, while a veg user can see them.
    gj_jain = api_get(client, jain_plain, "/api/dishes/search", q="gulab jamun", limit=12).json()["results"]
    assert all(c["jain_friendly"] is True for c in gj_jain)
    veg_user = eval_token("veg", [], "Bengaluru")
    veg_all = api_get(client, veg_user, "/api/dishes/search", limit=12).json()["results"]
    assert any(c["jain_friendly"] is False for c in veg_all), "veg user should see non-Jain veg dishes too"

    # A Jain+gluten user's results never contain gluten and stay jain-friendly.
    res2 = api_get(client, jain, "/api/dishes/search", limit=12).json()
    assert res2["total_eligible"] > 0
    for c in res2["results"]:
        assert "gluten" not in c["allergens"] and c["jain_friendly"] is True and c["veg_type"] == "veg"
    # Rava Upma (D0009) is jain-friendly but contains gluten/tree nut -> rejected for this profile.
    upma = add_to_cart(client, jain, D_JAIN, 1)
    assert upma.status_code == 409 and err_code(upma) in ("ALLERGEN_CONFLICT", "DIET_CONFLICT")


def test_unverified_allergen_data_excluded_from_search(client, eval_token, db):
    """A dish with malformed allergen data must never be returned by the safety-filtered search."""
    from app.models import Dish

    original = None
    with SessionLocal() as s:
        d = s.get(Dish, "D0001")  # Mysore Masala Dosa, R001 Bengaluru, allergens []
        original = list(d.allergens)
        d.allergens = None  # unverified: NULL instead of an array
        s.commit()
    try:
        token = eval_token("veg", [], "Bengaluru")
        res = api_get(client, token, "/api/dishes/search", q="mysore masala dosa", limit=12).json()
        returned_ids = [c["dish_id"] for c in res["results"]]
        assert "D0001" not in returned_ids
        blocked = {b["dish_id"]: b for b in res["blocked_matches"]}
        if "D0001" in blocked:
            assert "ALLERGEN_UNVERIFIED" in blocked["D0001"]["codes"]
        # Cart mutation also rejects it.
        add = add_to_cart(client, token, "D0001", 1)
        assert add.status_code == 409 and err_code(add) == "ALLERGEN_UNVERIFIED"

        # Menu listing (eligible_only) excludes it and counts it as blocked.
        menu = api_get(client, token, "/api/restaurants/R001/menu").json()
        assert "D0001" not in [d["dish_id"] for d in menu["dishes"]]
        assert menu["blocked_count"] >= 1
    finally:
        with SessionLocal() as s:
            d = s.get(Dish, "D0001")
            d.allergens = original
            s.commit()


def test_closed_restaurant_never_accepts_orders(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    r = add_to_cart(client, token, D_CLOSED, 1)
    assert r.status_code == 409 and err_code(r) == "RESTAURANT_CLOSED"
    assert "closed" in r.json()["error"]["message"].lower()

    # Closed restaurants are absent from search listings.
    res = api_get(client, token, "/api/dishes/search", q="dabeli", limit=12).json()
    assert all(c["restaurant"]["id"] != "R013" for c in res["results"])
    assert res["results"] == [] or res["total_eligible"] >= 0
    for c in res["results"]:
        assert c["restaurant"]["is_open"] is True

    # Listing with open_now=false shows the closed one flagged is_open=false.
    all_r = api_get(client, token, "/api/restaurants", open_now=False, limit=60).json()
    r013 = [x for x in all_r["restaurants"] if x["id"] == "R013"]
    assert r013 and r013[0]["is_open"] is False


def test_restaurant_closed_between_cart_and_preview_blocks_order(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, "D0001", 1).status_code == 200  # R001 open
    with SessionLocal() as s:
        r = s.get(Restaurant, "R001")
        assert r.is_open is True
        r.is_open = False
        s.commit()
    try:
        p = preview(client, token)
        assert p.status_code == 409 and err_code(p) == "RESTAURANT_CLOSED"
        cart = api_get(client, token, "/api/cart").json()
        assert cart["can_preview"] is False and cart["restaurant_open"] is False
    finally:
        with SessionLocal() as s:
            r = s.get(Restaurant, "R001")
            r.is_open = True
            s.commit()


def test_cart_single_restaurant_rule_and_replace(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, "D0001", 1).status_code == 200  # R001
    # D0153 Fruit Custard is R007 (Dosa Junction 7) - different restaurant.
    r = add_to_cart(client, token, "D0153", 1)
    assert r.status_code == 409 and err_code(r) == "CART_RESTAURANT_MISMATCH"
    assert r.json()["error"]["details"]["current_restaurant"]["id"] == "R001"
    assert r.json()["error"]["details"]["requested_restaurant"]["id"] == "R007"

    # Explicit replace starts a fresh cart at the new restaurant.
    r = add_to_cart(client, token, "D0153", 2, replace_existing=True)
    assert r.status_code == 200, r.text[:300]
    body = r.json()
    assert body["restaurant"]["id"] == "R007"
    assert [(i["dish_id"], i["quantity"]) for i in body["items"]] == [("D0153", 2)]
    assert body["can_preview"] is True
    assert body["totals"]["total"] > 0


def test_quantity_limits_and_set_remove_clear(client, eval_token):
    token = eval_token("veg", [], "Bengaluru")
    assert add_to_cart(client, token, "D0001", 1).status_code == 200
    over = add_to_cart(client, token, "D0001", 25)
    assert over.status_code == 422 and err_code(over) == "QUANTITY_LIMIT"
    # add mode accumulates
    c = add_to_cart(client, token, "D0001", 2).json()
    assert c["items"][0]["quantity"] == 3
    # set mode replaces the quantity, and set to 0 removes
    c = add_to_cart(client, token, "D0001", 1, mode="set").json()
    assert c["items"][0]["quantity"] == 1
    c = add_to_cart(client, token, "D0001", 0, mode="set").json()
    assert c["items"] == []
    # remove on an absent item is a clean 404
    rm = add_to_cart(client, token, "D0001", 0, mode="remove")
    assert rm.status_code == 404 and err_code(rm) == "CART_ITEM_NOT_FOUND"
    # patch & delete endpoints
    assert add_to_cart(client, token, "D0001", 1).status_code == 200
    p = client.patch("/api/cart/items/D0001", headers={"Authorization": f"Bearer {token}"}, json={"quantity": 4})
    assert p.status_code == 200 and p.json()["items"][0]["quantity"] == 4
    d = client.delete("/api/cart/items/D0001", headers={"Authorization": f"Bearer {token}"})
    assert d.status_code == 200 and d.json()["items"] == []
    assert add_to_cart(client, token, "D0001", 2).status_code == 200
    c = client.delete("/api/cart", headers={"Authorization": f"Bearer {token}"}).json()
    assert c["items"] == [] and c["restaurant"] is None and c["can_preview"] is False


def test_budget_cap_enforced_on_cart_and_override_requires_consent(client, eval_token):
    token = eval_token("veg", [], "Bengaluru", budget=500)
    CAP = 450.0  # one D0001 (Rs 343) all-in is ~Rs 405; two are ~Rs 730
    # 6 x D0001 (343) = 2058 subtotal, way above the Rs 450 cap.
    r = add_to_cart(client, token, "D0001", 6, budget_cap=CAP)
    assert r.status_code == 409 and err_code(r) == "BUDGET_EXCEEDED"
    details = r.json()["error"]["details"]
    assert details["budget_cap"] == CAP and details["total"] > CAP and details["over_by"] > 0

    # One dosa all-in fits under Rs 450
    ok = add_to_cart(client, token, "D0001", 1, budget_cap=CAP)
    assert ok.status_code == 200, ok.text[:300]
    body = ok.json()
    assert body["budget_cap"] == CAP and body["budget"]["within_budget"] is True and body["can_preview"] is True

    # Increasing beyond the cap without consent is rejected and leaves the cart unchanged.
    r = add_to_cart(client, token, "D0001", 2, mode="set")  # 2 x 343 = 686 + fees > 450
    assert r.status_code == 409 and err_code(r) == "BUDGET_EXCEEDED"
    assert api_get(client, token, "/api/cart").json()["items"][0]["quantity"] == 1

    # With explicit consent the item can be added, but the cart is flagged over budget.
    ov = add_to_cart(client, token, "D0001", 2, mode="set", override_budget=True)
    assert ov.status_code == 200, ov.text[:300]
    ob = ov.json()
    assert ob["items"][0]["quantity"] == 2
    assert ob["budget"]["within_budget"] is False
    assert ob["budget"]["over_by"] > 0
    assert ob["can_preview"] is False
    assert ob["budget_cap"] == CAP  # the cap is kept on the cart

    # Preview still refuses without accept_budget_override.
    p = preview(client, token)
    assert p.status_code == 409 and err_code(p) == "BUDGET_EXCEEDED"
    assert p.json()["error"]["details"]["budget_cap"] == CAP

    # With accept_budget_override=true preview succeeds and flags over_budget.
    p = preview(client, token, accept_budget_override=True)
    assert p.status_code == 200, p.text[:300]
    pj = p.json()
    assert pj["budget"]["over_budget"] is True and pj["budget"]["requires_budget_override_ack"] is True
    assert pj["budget"]["cap"] == CAP and pj["budget"]["over_by"] > 0

    # Placing requires acknowledge_budget_override=true.
    no_ack = client.post("/api/orders", headers={"Authorization": f"Bearer {token}"}, json={"confirmation_id": pj["confirmation_id"]})
    assert no_ack.status_code == 409 and err_code(no_ack) == "BUDGET_OVERRIDE_ACK_REQUIRED"
    placed = client.post(
        "/api/orders",
        headers={"Authorization": f"Bearer {token}"},
        json={"confirmation_id": pj["confirmation_id"], "acknowledge_budget_override": True},
    )
    assert placed.status_code == 201, placed.text[:300]
    order = placed.json()
    assert order["budget_overridden"] is True and order["budget_cap"] == CAP
    assert order["totals"]["total"] > CAP


def test_search_only_returns_safe_dishes_for_profile(client, eval_token):
    token = eval_token("veg", ["peanut", "dairy"], "Bengaluru")
    res = api_get(client, token, "/api/dishes/search", limit=12).json()
    assert res["ok"] is True and res["total_eligible"] > 0
    assert res["safety"]["diet"] == "veg"
    assert sorted(res["safety"]["allergens"]) == ["dairy", "peanut"]
    for c in res["results"]:
        assert c["veg_type"] == "veg"
        assert "peanut" not in c["allergens"] and "dairy" not in c["allergens"]
        assert "peanut" not in [a.lower() for a in c["allergens"]]
    # Every result is from an open restaurant.
    assert all(c["restaurant"]["is_open"] for c in res["results"])


def test_menu_api_filters_by_safety_and_dish_detail(client, eval_token):
    token = eval_token("veg", ["peanut"], "Bengaluru")
    menu = api_get(client, token, "/api/restaurants/R001/menu").json()
    assert menu["restaurant"]["id"] == "R001"
    assert menu["safe_dish_count"] == len(menu["dishes"]) > 0
    assert all("peanut" not in d["allergens"] and d["veg_type"] == "veg" for d in menu["dishes"])
    assert all(d["safety"]["safe"] is True for d in menu["dishes"])
    assert menu["blocked_count"] > 0  # R001 has non-veg/peanut items

    # Dish detail endpoint reports the safety verdict for the user; unsafe dish flagged unsafe.
    detail = api_get(client, token, "/api/dishes/D0010").json()
    assert detail["dish_id"] == "D0010" and detail["allergens"] == ["peanut"]
    assert detail["safety"]["safe"] is False
    assert "ALLERGEN_CONFLICT" in detail["safety"]["codes"]
    safe_detail = api_get(client, token, "/api/dishes/D0001").json()
    assert safe_detail["safety"]["safe"] is True and safe_detail["safety"]["codes"] == []
