"""The eight Twiggy Genie MCP tools.

Every tool is a thin, authenticated proxy to the Twiggy commerce REST API using the caller's own
bearer token. All business rules (Food Safety Shield, cart ownership, budget caps, confirmation
IDs, high-value double confirmation, order lifecycle) are enforced server-side by the API.

Tool errors are returned as MCP tool errors (`isError: true`) whose text content is the JSON
error envelope `{"error": {"code", "message", "details"}}`, so an LLM client can read the code
and react (for example, ask for a second confirmation on HIGH_VALUE_ACK_REQUIRED).
"""
from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import Field

from .api_client import ApiError, api_request

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _token(ctx: Context) -> str:
    headers = ctx.headers or {}
    auth = headers.get("authorization") or headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def _tool_error(exc: ApiError) -> CallToolResult:
    envelope = exc.envelope()
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(envelope, ensure_ascii=False))],
        structured_content=envelope,
        is_error=True,
    )


def _group_restaurants(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for card in results:
        r = card.get("restaurant") or {}
        rid = r.get("id")
        if not rid:
            continue
        g = groups.get(rid)
        if g is None:
            g = {
                "id": rid,
                "name": r.get("name"),
                "city": r.get("city"),
                "cuisine": r.get("cuisine"),
                "rating": r.get("rating"),
                "is_open": r.get("is_open"),
                "description": r.get("description", ""),
                "eta_minutes": card.get("eta_minutes"),
                "matching_dishes": [],
            }
            groups[rid] = g
        g["matching_dishes"].append(card)
        if card.get("eta_minutes") is not None:
            g["eta_minutes"] = min(g["eta_minutes"] or card["eta_minutes"], card["eta_minutes"])
    return list(groups.values())


def _order_extras(order: dict[str, Any]) -> dict[str, Any]:
    status = order.get("status", "")
    lifecycle = order.get("lifecycle") or []
    idx = order.get("current_step", -1)
    progress = 0
    if status == "CANCELLED":
        progress = 0
    elif status in lifecycle and len(lifecycle) > 1:
        progress = int(round(100 * idx / (len(lifecycle) - 1)))
    labels = {
        "PLACED": "Order placed",
        "ACCEPTED": "Restaurant accepted",
        "PREPARING": "Being prepared",
        "OUT_FOR_DELIVERY": "Out for delivery",
        "DELIVERED": "Delivered",
        "CANCELLED": "Cancelled",
    }
    order["id"] = order.get("order_id")
    order["status_label"] = labels.get(status, status.title())
    order["tracking"] = {
        "is_terminal": status in ("DELIVERED", "CANCELLED"),
        "can_cancel": bool(order.get("can_cancel")),
        "progress_percent": progress,
        "estimated_delivery_at": order.get("estimated_delivery_at"),
        "note": order.get("tracking_note"),
    }
    return order


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------
def register_tools(mcp: MCPServer) -> None:
    @mcp.tool()
    async def search_restaurants(
        ctx: Context,
        q: Annotated[str | None, Field(description="Dish or keyword to search for, e.g. 'biryani', 'dosa', 'paneer', 'dessert'. Omit for general recommendations.")] = None,
        city: Annotated[str | None, Field(description="Delivery city (defaults to the user's profile city). One of Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune.")] = None,
        cuisine: Annotated[str | None, Field(description="Cuisine filter: South Indian, Chinese, Street Food, Healthy, North Indian, Seafood, Biryani, Desserts.")] = None,
        max_total: Annotated[float | None, Field(description="Maximum all-in price in INR for one dish (dish + 5% GST + packaging + delivery).")] = None,
        min_spice: Annotated[int | None, Field(description="Minimum spice level 0-5 (use 3+ for 'spicy').")] = None,
        max_spice: Annotated[int | None, Field(description="Maximum spice level 0-5 (use 1-2 for 'mild').")] = None,
        max_eta_minutes: Annotated[int | None, Field(description="Maximum delivery ETA in minutes (prep + travel estimate).")] = None,
        diet: Annotated[Literal["veg", "jain", "eggetarian", "nonveg"] | None, Field(description="Optional extra diet restriction for this search. Can only tighten the user's profile diet, never loosen it.")] = None,
        exclude_allergens: Annotated[list[str] | None, Field(description="Extra allergens to exclude for this search (e.g. ['peanut', 'dairy']). Added to the user's profile allergens.")] = None,
        sort: Annotated[Literal["relevance", "rating", "eta", "price"] | None, Field(description="Sort order (default relevance).")] = None,
        min_rating: Annotated[float | None, Field(description="Minimum restaurant rating 0-5.")] = None,
        restaurant: Annotated[str | None, Field(description="Optional restaurant name filter (case-insensitive; all words must appear in the restaurant name). Use get_menu with a restaurant_id once found.")] = None,
        light: Annotated[bool, Field(description="Set true when the user asks for something light or a light meal.")] = False,
        limit: Annotated[int, Field(description="Maximum number of dish results (1-12).", ge=1, le=12)] = 6,
    ) -> dict[str, Any]:
        """Search open restaurants and dishes that are SAFE for the authenticated user.

        The backend Food Safety Shield filters every dish against the user's diet (veg / jain /
        eggetarian / nonveg) and allergen profile BEFORE ranking, using structured dish data only.
        Unsafe dishes are never returned in `results`; they may appear in `blocked_matches` with the
        reason code so you can explain why a specific craving cannot be fulfilled.

        Returns: `results` (ranked dish cards with restaurant, price, eta_minutes, total_for_one,
        match_reasons), `restaurants` (same results grouped by restaurant with matching_dishes),
        `total_eligible`, `blocked_matches`, `near_misses`, `excluded_counts`, `applied_filters`, `safety`.
        """
        try:
            data = await api_request(
                "GET",
                "/api/dishes/search",
                token=_token(ctx),
                params={
                    "q": q,
                    "city": city,
                    "cuisine": cuisine,
                    "max_total": max_total,
                    "min_spice": min_spice,
                    "max_spice": max_spice,
                    "max_eta_minutes": max_eta_minutes,
                    "diet": diet,
                    "exclude_allergens": exclude_allergens,
                    "sort": sort,
                    "min_rating": min_rating,
                    "restaurant": restaurant,
                    "light": light or None,
                    "limit": limit,
                },
            )
        except ApiError as exc:
            return _tool_error(exc)
        results = data.get("results") or []
        groups = _group_restaurants(results)
        data["restaurants"] = groups
        data["total_restaurants_matching"] = len(groups)
        data["returned"] = len(results)
        return data

    @mcp.tool()
    async def get_menu(
        ctx: Context,
        restaurant_id: Annotated[str, Field(description="Restaurant ID such as 'R001'.")],
        q: Annotated[str | None, Field(description="Optional keyword filter within the menu (e.g. 'paneer').")] = None,
        max_total: Annotated[float | None, Field(description="Optional maximum all-in price for one dish.")] = None,
    ) -> dict[str, Any]:
        """Get one restaurant's menu, filtered to dishes that are safe for the authenticated user.

        Only dishes that pass the Food Safety Shield are listed in `dishes`; `blocked_count` reports
        how many menu items were hidden for safety reasons. Closed restaurants are flagged with
        `restaurant.is_accepting_orders = false` and a `warning`; they cannot accept orders.
        """
        try:
            return await api_request(
                "GET",
                f"/api/restaurants/{restaurant_id}/menu",
                token=_token(ctx),
                params={"q": q, "max_total": max_total},
            )
        except ApiError as exc:
            return _tool_error(exc)

    @mcp.tool()
    async def add_to_cart(
        ctx: Context,
        dish_id: Annotated[str, Field(description="Dish ID such as 'D0001'.")],
        quantity: Annotated[int, Field(description="Quantity (1-20). With mode='remove' this is ignored.", ge=0, le=50)] = 1,
        mode: Annotated[Literal["add", "set", "remove"], Field(description="'add' increases quantity, 'set' replaces it with an absolute quantity, 'remove' deletes the dish.")] = "add",
        budget_cap: Annotated[float | None, Field(description="Optional all-in budget cap in INR for the whole cart, set when the user states a budget. Any cart total above it is rejected with BUDGET_EXCEEDED until the user explicitly overrides.")] = None,
        clear_budget_cap: Annotated[bool, Field(description="Remove any previously set budget cap.")] = False,
        replace_existing: Annotated[bool, Field(description="Replace the whole cart with this dish. Only use after the user explicitly agrees to replace their existing cart.")] = False,
        override_budget: Annotated[bool, Field(description="Set true ONLY after the user explicitly agrees to exceed their stated budget cap. Allows this cart change to go over the cap (the cap is kept). The later preview_order needs accept_budget_override=true and place_order needs acknowledge_budget_override=true.")] = False,
    ) -> dict[str, Any]:
        """Add, update or remove a dish in the user's cart (one restaurant per cart).

        The backend re-validates the dish against the user's diet and allergens and enforces the
        budget cap on every change. Any cart change invalidates outstanding order previews.
        Returns the full updated cart view: `items`, `totals`, `eta_minutes`, `budget`,
        `restaurant`, `restaurant_open`, `can_preview`, `safety`, `version`.

        Common errors: ALLERGEN_CONFLICT, ALLERGEN_UNVERIFIED, DIET_CONFLICT, RESTAURANT_CLOSED,
        CART_RESTAURANT_MISMATCH (ask the user before retrying with replace_existing=true),
        BUDGET_EXCEEDED (offer a cheaper option; only override after explicit user consent).
        """
        try:
            data = await api_request(
                "POST",
                "/api/cart/items",
                token=_token(ctx),
                json_body={
                    "dish_id": dish_id,
                    "quantity": quantity,
                    "mode": mode,
                    "budget_cap": budget_cap,
                    "clear_budget_cap": clear_budget_cap,
                    "replace_existing": replace_existing,
                    "override_budget": override_budget,
                },
            )
        except ApiError as exc:
            return _tool_error(exc)
        data["ok"] = True
        data["action"] = "removed" if mode == "remove" or quantity == 0 else ("added" if mode == "add" else "updated")
        return data

    @mcp.tool()
    async def view_cart(ctx: Context) -> dict[str, Any]:
        """View the authenticated user's current cart with live totals, ETA, budget status and safety status."""
        try:
            data = await api_request("GET", "/api/cart", token=_token(ctx))
        except ApiError as exc:
            return _tool_error(exc)
        data["ok"] = True
        data["empty"] = not bool(data.get("items"))
        return data

    @mcp.tool()
    async def preview_order(
        ctx: Context,
        address_id: Annotated[str | None, Field(description="Optional saved address ID; defaults to the user's default address.")] = None,
        delivery_instructions: Annotated[str | None, Field(description="Optional delivery instructions (max 300 chars).")] = None,
        accept_budget_override: Annotated[bool, Field(description="Set true ONLY after the user explicitly agrees to exceed their stated budget cap.")] = False,
    ) -> dict[str, Any]:
        """Validate the cart and create an order preview with a single-use confirmation ID. Does NOT order.

        Returns `confirmation_id` (bound to this user, this exact cart, address and total; expires in
        `expires_in_seconds`), `items`, `totals`, `eta_minutes`, `restaurant`, `address`, `high_value`,
        `requires_high_value_confirmation` (true when total > Rs 2000), `budget`, `expires_at` and
        `next_step`. Show the preview to the user and wait for their explicit confirmation before
        calling place_order. Calling preview_order again supersedes older confirmation IDs.
        """
        try:
            data = await api_request(
                "POST",
                "/api/orders/preview",
                token=_token(ctx),
                json_body={
                    "address_id": address_id,
                    "delivery_instructions": delivery_instructions,
                    "accept_budget_override": accept_budget_override,
                },
            )
        except ApiError as exc:
            return _tool_error(exc)
        totals = data.get("totals") or {}
        data["total"] = totals.get("total")
        data["subtotal"] = totals.get("subtotal")
        data["tax"] = totals.get("tax")
        data["delivery_fee"] = totals.get("delivery_fee")
        data["packaging_fee"] = totals.get("packaging_fee")
        data["item_count"] = sum(int(i.get("quantity", 0)) for i in data.get("items") or [])
        data["delivery_address"] = data.get("address")
        return data

    @mcp.tool()
    async def place_order(
        ctx: Context,
        confirmation_id: Annotated[str, Field(description="The confirmation_id returned by the LATEST preview_order for this exact cart.")],
        acknowledge_high_value: Annotated[bool, Field(description="Must be true for orders above Rs 2000, and ONLY after the user has explicitly confirmed the high-value total a second time.")] = False,
        acknowledge_budget_override: Annotated[bool, Field(description="Must be true when the preview was over the user's budget cap and the user explicitly agreed to exceed it.")] = False,
    ) -> dict[str, Any]:
        """Place the order using a confirmation ID from preview_order. Call ONLY after explicit user confirmation.

        The backend verifies that the confirmation belongs to this user, is unexpired, unused, matches
        the current cart fingerprint and totals, and that the restaurant is open and every item is
        still safe. Orders above Rs 2000 need `acknowledge_high_value=true` after a SECOND explicit
        confirmation. On success returns the created order (`order_id`, `order_number`, `status`,
        `items`, `totals`, `eta_minutes`, `timeline`) and clears the cart.

        Errors: CONFIRMATION_NOT_FOUND, CONFIRMATION_EXPIRED, CONFIRMATION_ALREADY_USED,
        CONFIRMATION_SUPERSEDED, CONFIRMATION_CART_CHANGED, HIGH_VALUE_ACK_REQUIRED,
        BUDGET_OVERRIDE_ACK_REQUIRED, RESTAURANT_CLOSED, allergen/diet conflict codes.
        """
        try:
            data = await api_request(
                "POST",
                "/api/orders",
                token=_token(ctx),
                json_body={
                    "confirmation_id": confirmation_id,
                    "acknowledge_high_value": acknowledge_high_value,
                    "acknowledge_budget_override": acknowledge_budget_override,
                },
            )
        except ApiError as exc:
            return _tool_error(exc)
        return _order_extras(data)

    @mcp.tool()
    async def track_order(
        ctx: Context,
        order_id: Annotated[str, Field(description="Order ID (UUID) or order number such as 'TG-20261224-AB12CD'.")],
    ) -> dict[str, Any]:
        """Track one of the user's orders: current status, timeline, ETA and whether it can still be cancelled.

        Lifecycle: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED (or CANCELLED).
        Returns `status`, `status_label`, `timeline`, `items`, `totals`, `eta_minutes`, `tracking`
        (is_terminal, can_cancel, progress_percent). Only the owner's orders are visible.
        """
        try:
            data = await api_request("GET", f"/api/orders/{order_id}", token=_token(ctx))
        except ApiError as exc:
            return _tool_error(exc)
        return _order_extras(data)

    @mcp.tool()
    async def cancel_order(
        ctx: Context,
        order_id: Annotated[str, Field(description="Order ID (UUID) or order number such as 'TG-20261224-AB12CD'.")],
        reason: Annotated[str | None, Field(description="Optional cancellation reason.")] = None,
    ) -> dict[str, Any]:
        """Cancel one of the user's orders. Allowed only while the order is PLACED or ACCEPTED.

        Once the order is PREPARING, OUT_FOR_DELIVERY or DELIVERED it can no longer be cancelled
        (ORDER_NOT_CANCELLABLE). Returns the updated order with status CANCELLED and its timeline.
        """
        try:
            data = await api_request(
                "POST",
                f"/api/orders/{order_id}/cancel",
                token=_token(ctx),
                json_body={"reason": reason or "Cancelled by customer"},
            )
        except ApiError as exc:
            return _tool_error(exc)
        data["cancelled"] = True
        return _order_extras(data)


TOOL_NAMES: tuple[str, ...] = (
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
)
