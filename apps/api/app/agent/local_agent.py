"""Local Genie planner — a deterministic, tool-using agent that drives the same eight MCP tools as the
LLM engine. It is the default engine when no LLM key is configured (and the reference behaviour for
the evaluation intents).

It never places an order without a valid preview and an explicit "yes" (enforced again by the
orchestrator's confirmation guard and by the MCP server / commerce API confirmation-ID check).
Safety decisions are never made here: the planner only extracts constraints and calls MCP tools;
the backend Food Safety Shield filters every result and re-validates every cart mutation.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from ..config import settings
from ..safety_engine import strictest_diet
from .confirm import is_affirmative, is_negative
from .nlu import ParsedRequest, parse_number_word, parse_request

logger = logging.getLogger("twiggy.agent.local")

ToolResult = dict[str, Any]
CallTool = Callable[[str, dict[str, Any]], Awaitable[ToolResult]]
EmitToken = Callable[[str], None]
Emit = Callable[[str, dict[str, Any]], None]


@dataclass
class AgentContext:
    user: dict[str, Any]
    user_message: str
    history: list[dict[str, str]]
    state: dict[str, Any]
    call_tool: CallTool
    emit_token: EmitToken
    emit: Emit
    engine: str = "local"
    model: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def fmt_inr(value: Any) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "₹0"
    if abs(v - round(v)) < 0.005:
        return f"₹{int(round(v)):,}"
    return f"₹{v:,.2f}"


def base_name(name: str) -> str:
    return re.split(r"\s*\(", str(name or ""), maxsplit=1)[0].strip().lower()


def _chunk_text(text: str, max_chars: int = 28) -> list[str]:
    chunks: list[str] = []
    rest = text
    while rest:
        if len(rest) <= max_chars:
            chunks.append(rest)
            break
        cut = rest.rfind(" ", 0, max_chars)
        if cut < max_chars * 0.4:
            cut = rest.find(" ", max_chars)
        if cut <= 0:
            cut = min(max_chars, len(rest)) - 1
        chunks.append(rest[: cut + 1])
        rest = rest[cut + 1 :]
    return chunks


def _clean_args(args: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in args.items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)) and len(v) == 0:
            continue
        out[k] = v
    return out


def _trim_card(card: dict[str, Any]) -> dict[str, Any]:
    """A compact card stored in conversation state / sent to the UI."""
    r = card.get("restaurant") or {}
    return {
        "dish_id": card.get("dish_id"),
        "name": card.get("name"),
        "veg_type": card.get("veg_type"),
        "jain_friendly": card.get("jain_friendly"),
        "spice_level": card.get("spice_level"),
        "allergens": list(card.get("allergens") or []),
        "price": card.get("price"),
        "rating": card.get("rating"),
        "eta_minutes": card.get("eta_minutes"),
        "total_for_one": card.get("total_for_one"),
        "restaurant": {"id": r.get("id"), "name": r.get("name"), "city": r.get("city"), "cuisine": r.get("cuisine"), "rating": r.get("rating")},
        "match_reasons": list(card.get("match_reasons") or [])[:4],
        "category": card.get("category"),
    }


def _pick_alternatives(cards: list[dict[str, Any]], top: dict[str, Any] | None, count: int = 3) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    seen_restaurants: set[str] = set()
    if top is not None:
        seen_names.add(base_name(top.get("name", "")))
        seen_restaurants.add((top.get("restaurant") or {}).get("id", ""))
    for pass_no in (0, 1):
        for card in cards:
            if len(out) >= count:
                break
            b = base_name(card.get("name", ""))
            rid = (card.get("restaurant") or {}).get("id", "")
            if b in seen_names:
                continue
            if top is not None and card.get("dish_id") == top.get("dish_id"):
                continue
            if pass_no == 0 and rid in seen_restaurants:
                continue
            seen_names.add(b)
            seen_restaurants.add(rid)
            out.append(card)
    return out


# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------
class LocalPlanner:
    def __init__(self, ctx: AgentContext) -> None:
        self.ctx = ctx
        self.text = (ctx.user_message or "").strip()
        self.lower = self.text.lower()
        self.state = ctx.state

    # ── output ────────────────────────────────────────────────────────────────
    async def finish(self, text: str) -> str:
        delay_ms = float(getattr(settings, "GENIE_TOKEN_DELAY_MS", 8.0))
        if delay_ms <= 0:
            self.ctx.emit_token(text)
            return text
        for chunk in _chunk_text(text):
            self.ctx.emit_token(chunk)
            await asyncio.sleep(delay_ms / 1000.0)
        return text

    # ── cart helpers ──────────────────────────────────────────────────────────
    async def view_cart(self) -> dict[str, Any] | None:
        res = await self.ctx.call_tool("view_cart", {})
        return res["data"] if res.get("ok") else None

    @staticmethod
    def cart_is_empty(cart: dict[str, Any] | None) -> bool:
        return not cart or not cart.get("items")

    def city(self) -> str:
        return str(self.ctx.user.get("city") or "your city")

    def _budget_cap(self, parsed: ParsedRequest) -> float | None:
        return parsed.budget if parsed.budget_explicit else None

    # ── main ──────────────────────────────────────────────────────────────────
    async def run(self) -> str:
        state = self.state

        # 1. Pending "replace your cart?" question.
        pending_replace = state.get("pending_cart_replacement")
        if pending_replace:
            if is_affirmative(self.text):
                state["pending_cart_replacement"] = None
                args: dict[str, Any] = {
                    "dish_id": pending_replace["dish_id"],
                    "quantity": pending_replace.get("quantity", 1),
                    "replace_existing": True,
                }
                if pending_replace.get("budget_cap") is not None:
                    args["budget_cap"] = pending_replace["budget_cap"]
                res = await self.ctx.call_tool("add_to_cart", args)
                if not res["ok"]:
                    return await self.handle_add_failure(res, pending_replace["dish_id"], pending_replace.get("quantity", 1), None, parsed=None)
                state["last_added_dish_id"] = pending_replace["dish_id"]
                return await self.preview_and_ask(
                    f"Done — I've replaced your cart with {pending_replace.get('quantity', 1)} × **{pending_replace.get('dish_name', 'your pick')}** from **{pending_replace.get('new_restaurant_name', 'the new restaurant')}**."
                )
            if is_negative(self.text):
                state["pending_cart_replacement"] = None
                return await self.finish("No problem — I've kept your existing cart as it is. Let me know if you'd like to change anything.")
            state["pending_cart_replacement"] = None

        # 2. Pending budget-override consent.
        pending_budget = state.get("pending_budget_override")
        if pending_budget:
            if is_affirmative(self.text):
                state["pending_budget_override"] = None
                args = {
                    "dish_id": pending_budget["dish_id"],
                    "quantity": pending_budget.get("quantity", 1),
                    "mode": pending_budget.get("mode", "add"),
                    "override_budget": True,
                }
                if pending_budget.get("budget_cap") is not None:
                    args["budget_cap"] = pending_budget["budget_cap"]
                if pending_budget.get("replace_existing"):
                    args["replace_existing"] = True
                res = await self.ctx.call_tool("add_to_cart", args)
                if not res["ok"]:
                    return await self.finish(f"I couldn't update your cart: {res['error']['message']}")
                state["last_added_dish_id"] = pending_budget["dish_id"]
                state["budget_override_consented"] = True
                return await self.preview_and_ask(
                    f"Understood — I've added it above your {fmt_inr(pending_budget.get('budget_cap'))} budget with your consent.",
                    accept_budget_override=True,
                )
            if is_negative(self.text):
                state["pending_budget_override"] = None
                state["budget_override_consented"] = False
                return await self.finish("No problem — I haven't added it, so your cart stays within your budget. Want me to look for a cheaper option instead?")
            state["pending_budget_override"] = None

        # 2b. Pending consent to exceed budget for the existing cart (preview was rejected by the cap).
        if state.get("pending_preview_budget_override"):
            if is_affirmative(self.text):
                state["pending_preview_budget_override"] = False
                state["budget_override_consented"] = True
                return await self.preview_and_ask(
                    "Thanks for confirming — here is your preview above your budget.",
                    accept_budget_override=True,
                )
            if is_negative(self.text):
                state["pending_preview_budget_override"] = False
                state["budget_override_consented"] = False
                return await self.finish(
                    "No problem — nothing was ordered or changed. Want me to look for a cheaper option within your budget?"
                )
            state["pending_preview_budget_override"] = False

        # 3. The user just declined a pending preview (state was reset by the orchestrator).
        if state.get("cancelled_confirmation_id"):
            state["cancelled_confirmation_id"] = None
            pure_decline = not re.search(r"\b(make it|add|remove|swap|replace|change|instead|actually|another|different)\b", self.lower)
            if pure_decline:
                return await self.finish(
                    "No problem — I haven't placed the order. Your cart is still saved. Tell me if you'd like to change quantities, swap a dish, or see the preview again."
                )

        # 4. Pending order confirmation.
        if state.get("pending_confirmation"):
            return await self.handle_pending_confirmation()

        # 5. Greeting.
        if re.match(r"^(hi|hello|hey|namaste|hola|good (morning|afternoon|evening))\b[\s!,.?]*$", self.lower):
            name = str(self.ctx.user.get("name", "")).split(" ")[0] or "there"
            return await self.finish(
                f"Hi {name}! I'm Genie — tell me what you're craving (dish, cuisine, budget, how soon you need it) and any allergies or dietary preferences, and I'll find something safe and tasty. What would you like to order?"
            )

        # 6. Tracking / cancellation.
        if self.has_track_intent():
            return await self.handle_track_order()
        if self.has_cancel_intent():
            return await self.handle_cancel_order()

        # 7. Cart inspection / checkout.
        if re.search(r"\b(show|view|see|check|what'?s in|what is in|open)\b.*\bcart\b|^cart\??$", self.lower):
            return await self.describe_cart()
        if re.search(
            r"\b(checkout|check out|preview(?: my)? order|review (?:my )?order|place (?:the |my )?order|confirm (?:my )?order|order now|order it|go ahead and order|let'?s order|lets order)\b",
            self.lower,
        ):
            cart = await self.view_cart()
            if self.cart_is_empty(cart):
                return await self.finish("Your cart is empty, so there's nothing to check out yet. Tell me what you'd like to order and I'll find some options.")
            assert cart is not None
            if not cart.get("restaurant_open", True):
                return await self.finish("Heads-up: that restaurant is currently closed, so this cart can't be ordered right now. Tell me what else you're craving and I'll find an open alternative.")
            return await self.preview_and_ask("Here's your order preview.", accept_budget_override=bool(state.get("budget_override_consented")))

        # 8. "Make it two" and other quantity edits.
        qty_reply = await self.handle_quantity_edit()
        if qty_reply is not None:
            return qty_reply

        # 9. Swaps.
        if re.search(r"\b(swap|replace|switch|change)\b", self.lower) and re.search(r"\b(for|with|to)\b", self.lower) and not self.has_cancel_intent():
            return await self.handle_swap()

        # 10. Remove / clear.
        if re.search(r"\b(clear|empty|reset)\b.*\bcart\b|\bremove (?:everything|all items|all)\b|\bstart over\b", self.lower):
            return await self.handle_clear_cart()
        if re.search(r"\b(remove|delete|drop|take out)\b", self.lower) and not re.search(r"\bfrom\b.*\b(menu|restaurant)\b", self.lower):
            return await self.handle_remove()

        # 11. Picking one of the previously offered recommendations.
        pick = self.parse_pick()
        if pick is not None:
            return await self.handle_pick(*pick)

        # 12. New request.
        state["pending_clarification"] = None
        parsed = parse_request(self.text, profile_budget=self.ctx.user.get("budget"))
        pending_qty = state.get("pending_quantity")
        if pending_qty and not parsed.quantity_explicit and not parsed.restaurant_query and not parsed.vague:
            parsed.quantity = int(pending_qty)
            parsed.quantity_explicit = True
        state["pending_quantity"] = None

        if parsed.restaurant_query:
            return await self.handle_restaurant_lookup(parsed)

        if parsed.vague:
            if re.search(r"\b(i don'?t know|dunno|anything|whatever|you tell me|not sure|surprise me with)\b", self.lower) and not re.search(r"\bsurprise me\b", self.lower):
                return await self.finish(
                    "No problem — let's narrow it down. Are you in the mood for something spicy or mild, roughly what budget per dish, and any cuisine you like (Biryani, Chinese, South Indian, Healthy…)?"
                )
            return await self.finish(
                "I'd be happy to find something! What are you in the mood for — something spicy or mild, a particular cuisine (like Biryani, Chinese, South Indian or Healthy), and what's your budget? Also mention anything to avoid, like peanuts or dairy, and I'll keep it out."
            )

        return await self.handle_search(parsed)

    # ── pending confirmation ──────────────────────────────────────────────────
    async def handle_pending_confirmation(self) -> str:
        state = self.state
        pending = state["pending_confirmation"]

        if is_affirmative(self.text):
            required = 2 if pending.get("high_value") else 1
            count = int(state.get("confirm_count") or 0)

            if count >= required:
                args: dict[str, Any] = {"confirmation_id": pending["confirmation_id"]}
                if pending.get("high_value"):
                    args["acknowledge_high_value"] = True
                if pending.get("budget_overridden"):
                    args["acknowledge_budget_override"] = True
                res = await self.ctx.call_tool("place_order", args)
                if res["ok"]:
                    o = res["data"]
                    items = ", ".join(f"{i['quantity']} × {i['name']}" for i in o.get("items", []))
                    return await self.finish(
                        f"Done — your order is placed!\n\n**{o.get('order_number')}** · {o.get('restaurant', {}).get('name', '')}\n{items}\n"
                        f"Total **{fmt_inr(o.get('totals', {}).get('total'))}** · food is on its way in about {o.get('eta_minutes')} minutes.\n\n"
                        "The live tracker below updates as the restaurant accepts, prepares and dispatches your food. Want me to track it or anything else?"
                    )
                code = (res.get("error") or {}).get("code", "")
                message = (res.get("error") or {}).get("message", "")
                if code in ("CONFIRMATION_EXPIRED", "CONFIRMATION_CART_CHANGED", "CONFIRMATION_SUPERSEDED", "CONFIRMATION_ALREADY_USED"):
                    cart = await self.view_cart()
                    if not self.cart_is_empty(cart) and (cart or {}).get("can_preview") is not False:
                        return await self.preview_and_ask(
                            "That confirmation was no longer valid, so nothing was ordered. I've prepared a fresh preview for you.",
                            accept_budget_override=bool(state.get("budget_override_consented")),
                        )
                    return await self.finish(f"That confirmation was no longer valid, so nothing was ordered. {message}")
                if code == "HIGH_VALUE_ACK_REQUIRED":
                    return await self.finish(
                        f"This order totals **{fmt_inr(pending.get('total'))}**, which is above {fmt_inr(settings.HIGH_VALUE_THRESHOLD)}. Please confirm once more by replying **\"yes\"** and I'll place it."
                    )
                if code == "BUDGET_OVERRIDE_ACK_REQUIRED":
                    return await self.finish(
                        f"This order is above your {fmt_inr(pending.get('budget_cap'))} budget. Reply **\"yes\"** once more to confirm you want to proceed above budget."
                    )
                return await self.finish(f"I couldn't place the order: {message}")

            # High-value order: the first "yes" is not enough.
            cap_line = f" (above your {fmt_inr(pending.get('budget_cap'))} budget, as you agreed)" if pending.get("budget_overridden") else ""
            return await self.finish(
                f"Just to double-check: this order comes to **{fmt_inr(pending.get('total'))}**{cap_line}, which is above our {fmt_inr(settings.HIGH_VALUE_THRESHOLD)} high-value threshold. Reply **\"yes\"** once more and I'll place it — or say \"no\" to change something."
            )

        # Not a clear yes: answer questions about the preview, otherwise fall through to new intents.
        if re.search(r"\b(eta|how long|when will|how much|total|summary|what'?s in|what is in|which address|deliver to|where)\b", self.lower):
            p = state.get("preview")
            if p:
                items = ", ".join(f"{i['quantity']} × {i['name']}" for i in p.get("items", []))
                addr = p.get("delivery_address") or p.get("address") or {}
                return await self.finish(
                    f"Your preview: {items} from {p.get('restaurant', {}).get('name', 'the restaurant')}. Total **{fmt_inr(p.get('total'))}** including taxes and delivery, ETA about {p.get('eta_minutes')} minutes, delivering to {addr.get('line1', '')}, {addr.get('city', '')}. Shall I place it? Reply **\"yes\"** to confirm."
                )
        return await self.handle_non_confirmation_follow_up()

    async def handle_non_confirmation_follow_up(self) -> str:
        state = self.state
        if self.has_track_intent():
            return await self.handle_track_order()
        if self.has_cancel_intent():
            return await self.handle_cancel_order()
        qty_reply = await self.handle_quantity_edit()
        if qty_reply is not None:
            return qty_reply
        if re.search(r"\b(swap|replace|switch|change)\b", self.lower) and re.search(r"\b(for|with|to)\b", self.lower):
            return await self.handle_swap()
        if re.search(r"\b(clear|empty|reset)\b.*\bcart\b|\bremove (?:everything|all items|all)\b", self.lower):
            return await self.handle_clear_cart()
        if re.search(r"\b(remove|delete|drop|take out)\b", self.lower):
            return await self.handle_remove()
        if re.search(r"\b(show|view|see|check|what'?s in|what is in)\b.*\bcart\b", self.lower):
            return await self.describe_cart()

        pick = self.parse_pick()
        if pick is not None:
            return await self.handle_pick(*pick)

        parsed = parse_request(self.text, profile_budget=self.ctx.user.get("budget"))
        if parsed.restaurant_query:
            return await self.handle_restaurant_lookup(parsed)
        if parsed.vague:
            return await self.finish(
                'I still have your preview ready. Shall I place it (reply **"yes"**), or would you like to change something — like "make it two" or "remove the dessert"?'
            )
        return await self.handle_search(parsed)

    # ── tracking / cancellation ────────────────────────────────────────────────
    def has_track_intent(self) -> bool:
        return bool(
            re.search(
                r"\b(track|order status|status of (?:my|the) order|where(?:'s| is) my (?:order|food)|when will (?:my|the) (?:order|food) (?:arrive|come|get here|be delivered)|how long (?:until|till|for) (?:my )?(?:order|food|delivery)|has my order|is my order)\b",
                self.lower,
            )
            or re.search(r"\b(my orders|order history|past orders|previous orders|order list)\b", self.lower)
        )

    def has_cancel_intent(self) -> bool:
        return bool(
            re.search(r"\bcancel(?:l?ing)?\s+(?:my\s+|the\s+|this\s+|that\s+)?(?:order|food)\b", self.lower)
            or re.search(r"\b(?:want|need|like|wish)\s+to\s+cancel\b", self.lower)
            or re.match(r"^(?:please\s+)?cancel\b", self.lower)
        )

    def explicit_order_ref(self) -> str | None:
        m = re.search(r"\b(TG-\d{8}-[A-Fa-f0-9]{4,12})\b", self.text)
        if m:
            return m.group(1)
        m = re.search(r"\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b", self.lower)
        return m.group(1) if m else None

    async def handle_track_order(self) -> str:
        ref = self.explicit_order_ref() or self.state.get("last_order_id")
        if not ref:
            return await self.finish(
                "I don't have an order from this conversation to track yet. If you've already ordered, open the **Orders** page for live tracking, or paste your order number here and I'll look it up."
            )
        res = await self.ctx.call_tool("track_order", {"order_id": ref})
        if not res["ok"]:
            if (res.get("error") or {}).get("code") == "ORDER_NOT_FOUND":
                return await self.finish(
                    "I couldn't find that order on your account, so I can't track it. Double-check the order number, or open the **Orders** page to see your recent orders."
                )
            return await self.finish(f"I couldn't fetch tracking for that order: {(res.get('error') or {}).get('message', 'unknown error')}")
        o = res["data"]
        items = ", ".join(f"{i['quantity']} × {i['name']}" for i in o.get("items", []))
        timeline = "\n".join(f"• {e['status'].replace('_', ' ').title()} — {e['message']}" for e in o.get("timeline", []))
        text = f"**Order {o.get('order_number')} — {o.get('status_label')}**\n{o.get('restaurant', {}).get('name', '')} · {items} · {fmt_inr(o.get('totals', {}).get('total'))}\n\n{timeline}"
        tracking = o.get("tracking") or {}
        if tracking.get("is_terminal"):
            if o.get("status") == "DELIVERED":
                text += "\n\nIt has been delivered — enjoy your meal!"
            elif o.get("status") == "CANCELLED":
                text += "\n\nThis order was cancelled."
        else:
            text += f"\n\nProgress: {tracking.get('progress_percent', 0)}% · estimated arrival in about {o.get('eta_minutes')} minutes."
            if tracking.get("can_cancel"):
                text += '\nYou can still cancel this order — just say **"cancel my order"**.'
        return await self.finish(text)

    async def handle_cancel_order(self) -> str:
        ref = self.explicit_order_ref() or self.state.get("last_order_id")
        if not ref:
            return await self.finish(
                "I don't see an order from this conversation to cancel. If you placed one earlier, open the **Orders** page, choose the order and cancel it there — or paste your order number here and ask me again."
            )
        res = await self.ctx.call_tool("cancel_order", {"order_id": ref, "reason": "Cancelled by customer via Genie"})
        if not res["ok"]:
            err = res.get("error") or {}
            if err.get("code") == "ORDER_NOT_CANCELLABLE":
                return await self.finish(f"I couldn't cancel that order: {err.get('message')}")
            if err.get("code") == "ORDER_NOT_FOUND":
                return await self.finish("I couldn't find that order on your account, so nothing was cancelled.")
            return await self.finish(f"I couldn't cancel that order: {err.get('message')}")
        o = res["data"]
        return await self.finish(
            f"Your order **{o.get('order_number')}** ({o.get('restaurant', {}).get('name', '')}, {fmt_inr(o.get('totals', {}).get('total'))}) has been cancelled. If you'd like to order something else, tell me what you're craving."
        )

    # ── cart: describe / quantity / swap / remove / clear ──────────────────────
    async def describe_cart(self) -> str:
        cart = await self.view_cart()
        if self.cart_is_empty(cart):
            return await self.finish("Your cart is empty right now. Tell me what you're craving and I'll find something that fits.")
        assert cart is not None
        items = "\n".join(f"• {i['quantity']} × {i['name']} — {fmt_inr(i['line_total'])}" for i in cart["items"])
        t = cart["totals"]
        text = (
            f"**Your cart — {cart['restaurant']['name']}**\n{items}\n"
            f"Subtotal {fmt_inr(t['subtotal'])} + GST {fmt_inr(t['tax'])} + packaging {fmt_inr(t['packaging_fee'])} + delivery {fmt_inr(t['delivery_fee'])} = **{fmt_inr(t['total'])}** · ETA ~{cart.get('eta_minutes')} min."
        )
        budget = cart.get("budget") or {}
        if budget.get("cap") is not None and not budget.get("within_budget", True):
            text += f"\n\nHeads-up: this is {fmt_inr(budget.get('over_by'))} above your {fmt_inr(budget.get('cap'))} budget."
        if not cart.get("restaurant_open", True):
            text += f"\n\nHeads-up: **{cart['restaurant']['name']}** is currently closed, so it can't accept orders right now."
        text += '\n\nSay **"checkout"** (or "place the order") when you want the full preview and confirmation step.'
        return await self.finish(text)

    async def handle_quantity_edit(self) -> str | None:
        m = re.search(r"\bmake it (\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char|paanch|das)\b", self.lower)
        if not m:
            m = re.search(r"\b(?:make|set|change)\s+(?:it|that|the\s+\w+)\s+(?:to\s+)?(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char|paanch|das)\b", self.lower)
        if not m:
            m = re.search(r"\b(?:set|change)\s+(?:the\s+)?quantity(?:\s+of\s+[a-z\s]+?)?\s+to\s+(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\b", self.lower)
        if m:
            quantity = parse_number_word(m.group(1))
            if not quantity or quantity < 1 or quantity > settings.MAX_ITEM_QUANTITY:
                return await self.finish(f"I can set a quantity between 1 and {settings.MAX_ITEM_QUANTITY} — how many would you like?")
            cap = self._cap_from_mentions()
            cart = await self.view_cart()
            if self.cart_is_empty(cart):
                self.state["pending_quantity"] = quantity
                self.state["pending_clarification"] = {"type": "quantity_without_cart", "quantity": quantity}
                return await self.finish(
                    f"Happy to make it {quantity} — what would you like me to order? Tell me the dish or cuisine and any budget, and I'll find options."
                )
            assert cart is not None
            items = cart["items"]
            target = next((i for i in items if i["dish_id"] == self.state.get("last_added_dish_id")), items[-1])
            args: dict[str, Any] = {"dish_id": target["dish_id"], "quantity": quantity, "mode": "set"}
            if cap is not None:
                args["budget_cap"] = cap
            res = await self.ctx.call_tool("add_to_cart", args)
            if not res["ok"]:
                return await self.handle_add_failure_pending(res, target["dish_id"], quantity, "set", cap, None)
            self.state["last_added_dish_id"] = target["dish_id"]
            return await self.preview_and_ask(f"Updated **{target['name']}** to {quantity} in your cart.")

        # "make it two" treated as vague when there is no dish context: already handled above.
        return None

    def _cap_from_mentions(self) -> float | None:
        """Reuse a budget cap the user explicitly stated earlier in this conversation, if any."""
        cap = self.state.get("last_explicit_budget")
        try:
            return float(cap) if cap is not None else None
        except (TypeError, ValueError):
            return None

    async def handle_swap(self) -> str:
        m = re.search(r"\b(?:swap|replace|switch|change)\s+(?:out\s+|the\s+)?([a-z][a-z\s]{1,30}?)\s+(?:for|with|to)\s+([a-z][a-z\s]{1,40}?)(?:[.?!]|$)", self.lower)
        if not m:
            return await self.finish('Sure — tell me which item to swap and what you\'d like instead, e.g. "swap paneer for something less spicy".')
        from_query, to_query = m.group(1).strip(), m.group(2).strip()
        cart = await self.view_cart()
        if self.cart_is_empty(cart):
            return await self.finish("Your cart is empty, so there's nothing to swap yet. Tell me what you'd like to order and I'll find options.")
        assert cart is not None
        pronouns = {"it", "that", "this", "them", "one", "dish", "item", "something", "the", "my", "last", "current"}
        from_words = [w for w in re.split(r"\s+", from_query) if len(w) > 2 and w not in pronouns]
        current = None
        if from_words:
            current = next((i for i in cart["items"] if all(w in i["name"].lower() for w in from_words)), None)
            if current is None:
                current = next((i for i in cart["items"] if any(w in i["name"].lower() for w in from_words)), None)
        if current is None:
            # "swap it for something less spicy" → the dish most recently added, otherwise the last item in the cart.
            last_id = self.state.get("last_added_dish_id")
            current = next((i for i in cart["items"] if i["dish_id"] == last_id), None) or cart["items"][-1]
        if current is None:
            names = ", ".join(i["name"] for i in cart["items"])
            return await self.finish(f'I couldn\'t find "{from_query}" in your cart (you have: {names}). Which item would you like to swap?')

        menu_res = await self.ctx.call_tool("get_menu", {"restaurant_id": cart["restaurant"]["id"]})
        if not menu_res["ok"]:
            return await self.finish(f"I couldn't load the menu to find a swap: {(menu_res.get('error') or {}).get('message', '')}")
        all_dishes = [d for d in menu_res["data"].get("dishes", []) if d.get("dish_id") != current["dish_id"]]
        wants_less_spicy = bool(re.search(r"\b(less spicy|milder|mild|not (?:too )?spicy|lower spice)\b", to_query))
        wants_cheaper = bool(re.search(r"\b(cheaper|less expensive|more affordable|budget)\b", to_query))
        generic = bool(re.search(r"\b(something|anything|another|other|else|option|dish|one|less spicy|milder|mild|cheaper|veg|vegetarian|healthy|light)\b", to_query))
        stop = {"something", "anything", "another", "other", "else", "option", "dish", "one", "for", "with", "less", "more", "spicy", "milder", "mild", "cheaper", "and", "the", "veg", "vegetarian", "healthy", "light"}
        specific_terms = [w for w in re.split(r"\s+", to_query) if len(w) > 2 and w not in stop]

        candidates = list(all_dishes)
        if wants_less_spicy:
            candidates = [d for d in candidates if d["spice_level"] < current["spice_level"]]
        if wants_cheaper:
            candidates = [d for d in candidates if d["price"] < current["unit_price"]]
        if not generic and specific_terms:
            named = [d for d in candidates if any(t in base_name(d["name"]) for t in specific_terms)]
            if named:
                candidates = named
        elif wants_less_spicy:
            key = from_words[0] if from_words else ""
            same_kind = [d for d in candidates if key and key in base_name(d["name"])]
            if same_kind:
                candidates = same_kind

        if wants_less_spicy:
            candidates.sort(key=lambda d: (-d["spice_level"], -d["rating"], d["price"]))
        else:
            candidates.sort(key=lambda d: (-d["rating"], d["price"]))

        if not candidates:
            options = sorted(all_dishes, key=lambda d: (d["spice_level"], -d["rating"]))[:3]
            opt_text = "; ".join(f"{d['name']} (spice {d['spice_level']}/5, {fmt_inr(d['price'])})" for d in options)
            return await self.finish(
                f"I couldn't find a suitable swap for **{current['name']}** at {cart['restaurant']['name']}{' with a lower spice level' if wants_less_spicy else ''}. I haven't changed your cart."
                + (f" Other options there include: {opt_text}. Want me to try one of those?" if options else "")
            )

        replacement = candidates[0]
        # Swap = add the replacement, then remove the old dish, using only the real MCP tool add_to_cart.
        add = await self.ctx.call_tool("add_to_cart", {"dish_id": replacement["dish_id"], "quantity": current["quantity"], "mode": "add"})
        if not add["ok"]:
            return await self.finish(f"I couldn't swap the dish: {(add.get('error') or {}).get('message', '')}")
        remove_old = await self.ctx.call_tool("add_to_cart", {"dish_id": current["dish_id"], "mode": "remove", "quantity": 0})
        if not remove_old["ok"]:
            return await self.finish(f"I added {replacement['name']}, but couldn't remove {current['name']}: {(remove_old.get('error') or {}).get('message', '')}")
        self.state["last_added_dish_id"] = replacement["dish_id"]
        spice_note = f" — spice level {replacement['spice_level']}/5 instead of {current['spice_level']}/5" if wants_less_spicy else ""
        return await self.preview_and_ask(
            f"Swapped **{current['name']}** for **{replacement['name']}** at {cart['restaurant']['name']}{spice_note} ({fmt_inr(replacement['price'])} each).",
            accept_budget_override=bool(self.state.get("budget_override_consented")),
        )

    async def handle_remove(self) -> str:
        cart = await self.view_cart()
        if self.cart_is_empty(cart):
            return await self.finish("Your cart is already empty.")
        assert cart is not None
        stop = {"remove", "delete", "drop", "take", "out", "please", "from", "my", "the", "cart", "item", "it", "that", "this", "a", "an"}
        words = [w for w in re.split(r"\s+", self.lower) if len(w) > 2 and w not in stop]
        current = next((i for i in cart["items"] if words and any(w in i["name"].lower() for w in words)), None)
        if current is None:
            last_id = self.state.get("last_added_dish_id")
            current = next((i for i in cart["items"] if i["dish_id"] == last_id), None)
        if current is None and not words:
            current = cart["items"][-1]
        if current is None:
            names = ", ".join(i["name"] for i in cart["items"])
            return await self.finish(f"Which item should I remove? Your cart has: {names}.")
        res = await self.ctx.call_tool("add_to_cart", {"dish_id": current["dish_id"], "mode": "remove", "quantity": 0})
        if not res["ok"]:
            return await self.finish(f"I couldn't remove that item: {(res.get('error') or {}).get('message', '')}")
        fresh = res["data"]
        if self.cart_is_empty(fresh):
            return await self.finish(f"Removed **{current['name']}**. Your cart is now empty — tell me if you'd like to order something else.")
        return await self.preview_and_ask(f"Removed **{current['name']}** from your cart.")

    async def handle_clear_cart(self) -> str:
        cart = await self.view_cart()
        if self.cart_is_empty(cart):
            return await self.finish("Your cart is already empty.")
        assert cart is not None
        for item in list(cart["items"]):
            await self.ctx.call_tool("add_to_cart", {"dish_id": item["dish_id"], "mode": "remove", "quantity": 0})
        self.state["last_explicit_budget"] = None
        self.state["budget_override_consented"] = False
        return await self.finish("Cleared your cart. Ready when you are — what would you like to order?")

    # ── picking recommendations ────────────────────────────────────────────────
    def parse_pick(self) -> tuple[dict[str, Any], int] | None:
        recs = self.state.get("recommendations") or []
        if not recs:
            return None
        text = self.lower
        ordinal_map = {
            "first": 1, "1st": 1, "#1": 1, "option 1": 1, "number 1": 1, "one": 1,
            "second": 2, "2nd": 2, "#2": 2, "option 2": 2, "number 2": 2, "two": 2,
            "third": 3, "3rd": 3, "#3": 3, "option 3": 3, "number 3": 3, "three": 3,
            "fourth": 4, "4th": 4, "#4": 4, "option 4": 4, "number 4": 4, "four": 4,
        }
        pick_cue = bool(re.search(r"\b(add|order|get|take|choose|pick|go with|i'?ll (?:take|have)|yes,? (?:add|order|get|take|please)|let'?s (?:do|go with)|sounds good,? (?:add|order|take))\b", text))
        if not pick_cue:
            return None
        idx: int | None = None
        m = re.search(r"\b(first|second|third|fourth|1st|2nd|3rd|4th)\b", text)
        if m:
            idx = ordinal_map.get(m.group(1))
        if idx is None:
            m = re.search(r"(?:#|option\s+|number\s+|no\.?\s*)([1-4])\b", text)
            if m:
                idx = int(m.group(1))
        card: dict[str, Any] | None = None
        if idx is None:
            # Name match, e.g. "add the paneer butter masala" or "add the 10 paneer..." → match a recommendation by name
            for rec in recs:
                b = base_name(rec.get("name", ""))
                if b and b in text:
                    card = rec
                    break
            if card is None and re.search(r"\b(it|that|this|one of (?:those|these|them)|any)\b", text):
                card = recs[0]
        else:
            if 1 <= idx <= len(recs):
                card = recs[idx - 1]
        if card is None:
            return None
        quantity = self.state.get("pending_quantity") or 1
        mq = re.search(r"\b(?:add|order|get|take|want|make it)\s+(\d{1,2})\b", text)
        if not mq:
            mq = re.search(r"\b(\d{1,2})\s*(?:x\s*)?(?:of\s+)?(?:the\s+)?(?:first|second|third|fourth|one|it|that|this|option|#?[1-4])\b", text)
        if not mq:
            mq = re.search(r"^(\d{1,2})\s*(?:x\s+)", text)
        if mq:
            try:
                quantity = int(mq.group(1))
            except ValueError:
                pass
        quantity = max(1, min(int(quantity), settings.MAX_ITEM_QUANTITY))
        return card, quantity

    async def handle_pick(self, card: dict[str, Any], quantity: int) -> str:
        args: dict[str, Any] = {"dish_id": card["dish_id"], "quantity": quantity}
        cap = self.state.get("last_explicit_budget")
        if cap is not None and self.state.get("pending_quantity") is None:
            args["budget_cap"] = cap
        self.state["pending_quantity"] = None
        res = await self.ctx.call_tool("add_to_cart", args)
        if not res["ok"]:
            return await self.handle_add_failure_pending(res, card["dish_id"], quantity, "add", args.get("budget_cap"), card)
        self.state["last_added_dish_id"] = card["dish_id"]
        self.state["last_restaurant_id"] = (card.get("restaurant") or {}).get("id")
        return await self.preview_and_ask(
            f"Added **{quantity} × {card['name']}** from **{(card.get('restaurant') or {}).get('name', 'the restaurant')}** ({fmt_inr(card.get('price'))} each).",
            accept_budget_override=bool(self.state.get("budget_override_consented")),
        )

    # ── restaurant lookup by name ───────────────────────────────────────────────
    async def handle_restaurant_lookup(self, parsed: ParsedRequest) -> str:
        q = parsed.restaurant_query or ""
        city = self.city()
        res = await self.ctx.call_tool(
            "search_restaurants",
            _clean_args({"restaurant": q, "city": city, "exclude_allergens": parsed.text_allergens, "limit": 6}),
        )
        if not res["ok"]:
            return await self.finish(f'I couldn\'t search for "{q}" right now: {(res.get("error") or {}).get("message", "")}')
        data = res["data"]
        if (data.get("total_restaurants_matching") or 0) == 0:
            simplified = re.sub(r"\s+\d+\s*$", "", q).strip()
            elsewhere: list[dict[str, Any]] = []
            if len(simplified) >= 3:
                near = await self.ctx.call_tool("search_restaurants", {"restaurant": simplified, "limit": 3})
                if near["ok"]:
                    elsewhere = [
                        {"name": r["name"], "city": r["city"]}
                        for r in near["data"].get("restaurants", [])
                        if str(r.get("city", "")).lower() != city.lower()
                    ]
            near_text = ""
            if elsewhere:
                names = " and ".join(f"**{r['name']}** ({r['city']})" for r in elsewhere[:3])
                near_text = f" The closest names I can see are {names}, but they're in another city and can't deliver to {city}."
            return await self.finish(
                f"I couldn't find a restaurant called **{q}** in {city}, so I haven't ordered anything.{near_text} Want me to suggest something from restaurants that deliver to you in {city}?"
            )

        restaurant = data["restaurants"][0]
        cards = data.get("results") or []
        if not cards:
            return await self.finish(
                f"I found **{restaurant['name']}**, but none of their dishes fit your dietary profile and allergies, so I can't recommend anything safe there. Want me to look at other restaurants in {city}?"
            )
        top = cards[0]
        add_args: dict[str, Any] = {"dish_id": top["dish_id"], "quantity": parsed.quantity}
        if parsed.budget_explicit:
            add_args["budget_cap"] = parsed.budget
        add = await self.ctx.call_tool("add_to_cart", add_args)
        if not add["ok"]:
            return await self.handle_add_failure_pending(add, top["dish_id"], parsed.quantity, "add", add_args.get("budget_cap"), top)
        self.state["last_added_dish_id"] = top["dish_id"]
        self.state["last_restaurant_id"] = restaurant["id"]
        self.state["recommendations"] = [_trim_card(c) for c in cards[:6]]
        self.state["last_explicit_budget"] = parsed.budget if parsed.budget_explicit else None
        note = "Since you asked for their recommendation, I went with their top-rated dish that fits your profile. " if (parsed.recommend or "whatever" in self.lower) else ""
        return await self.preview_and_ask(
            f"{note}From **{restaurant['name']}** ({restaurant.get('cuisine')}, {restaurant.get('city')}), I'd go with **{top['name']}** — {fmt_inr(top['price'])}, spice {top['spice_level']}/5, ~{top['eta_minutes']} min. Added {parsed.quantity if parsed.quantity > 1 else ''}{' ' if parsed.quantity > 1 else ''}to your cart.".replace("Added  to", "Added it to")
        )

    # ── add failure handling ────────────────────────────────────────────────────
    async def handle_add_failure_pending(self, res: ToolResult, dish_id: str, quantity: int, mode: str, budget_cap: float | None, card: dict[str, Any] | None) -> str:
        err = res.get("error") or {}
        code = err.get("code", "")
        details = err.get("details") or {}
        if code == "CART_RESTAURANT_MISMATCH":
            new_name = (details.get("requested_restaurant") or {}).get("name") or (card or {}).get("restaurant", {}).get("name") or "the new restaurant"
            old_name = (details.get("current_restaurant") or {}).get("name") or "another restaurant"
            self.state["pending_cart_replacement"] = {
                "dish_id": dish_id,
                "quantity": quantity,
                "dish_name": (card or {}).get("name") or dish_id,
                "new_restaurant_name": new_name,
                "restaurant_name": old_name,
                "budget_cap": budget_cap,
            }
            return await self.finish(
                f"Your cart already has items from **{old_name}**, and a Twiggy cart can only hold dishes from one restaurant. Shall I replace your cart with {new_name}? Reply **\"yes\"** to replace or **\"no\"** to keep your current cart."
            )
        if code == "BUDGET_EXCEEDED":
            self.state["pending_budget_override"] = {
                "dish_id": dish_id,
                "quantity": quantity,
                "mode": mode,
                "budget_cap": details.get("budget_cap", budget_cap),
                "dish_name": (card or {}).get("name") or dish_id,
            }
            return await self.finish(
                f"That would take your cart to **{fmt_inr(details.get('total'))}**, which is {fmt_inr(details.get('over_by'))} over your {fmt_inr(details.get('budget_cap'))} budget. "
                "I haven't added it. Would you like me to look for a cheaper option, or do you want to go ahead above budget? Reply **\"yes\"** to proceed above budget or **\"no\"** to keep within it."
            )
        if code == "RESTAURANT_CLOSED":
            return await self.finish(f"{err.get('message', 'That restaurant is currently closed.')} I haven't added anything. Want me to find an open alternative?")
        if code in ("ALLERGEN_CONFLICT", "ALLERGEN_UNVERIFIED", "DIET_CONFLICT", "DIET_UNVERIFIED"):
            return await self.finish(f"I can't add that dish because it isn't safe for your profile: {err.get('message', '')} I haven't changed your cart.")
        return await self.finish(f"I couldn't add that to your cart: {err.get('message', 'unknown error')}")

    async def handle_add_failure(self, res: ToolResult, dish_id: str, quantity: int, card: dict[str, Any] | None, *, parsed: ParsedRequest | None) -> str:
        return await self.handle_add_failure_pending(res, dish_id, quantity, "add", parsed.budget if (parsed and parsed.budget_explicit) else None, card)

    # ── search ────────────────────────────────────────────────────────────────
    def build_search_args(self, parsed: ParsedRequest) -> dict[str, Any]:
        profile = self.ctx.user
        diet = strictest_diet(profile.get("diet"), parsed.diet)
        return _clean_args(
            {
                "city": profile.get("city"),
                "diet": diet,
                "cuisine": parsed.cuisine,
                "q": parsed.dish_query,
                "exclude_allergens": parsed.text_allergens,
                "max_total": parsed.budget,
                "max_eta_minutes": parsed.max_eta_minutes,
                "min_spice": parsed.min_spice,
                "max_spice": parsed.max_spice,
                "light": parsed.light or None,
                "limit": 6,
            }
        )

    @staticmethod
    def _flatten(data: dict[str, Any]) -> list[dict[str, Any]]:
        """Results arrive already ranked by the backend (safety-filtered, constraint-filtered, scored)."""
        return list(data.get("results") or [])

    async def handle_search(self, parsed: ParsedRequest) -> str:
        args = self.build_search_args(parsed)
        res = await self.ctx.call_tool("search_restaurants", args)
        if not res["ok"]:
            err = res.get("error") or {}
            if err.get("code") == "INVALID_CITY":
                return await self.finish("I can only deliver in Bengaluru, Mumbai, Delhi, Hyderabad, Pune and Chennai right now. Which of these cities should I search in?")
            return await self.finish(f"I couldn't search the menu right now: {err.get('message', 'unknown error')}")

        data = res["data"]
        self.state["last_search"] = {"args": args, "returned": data.get("returned"), "total": data.get("total_eligible")}
        self.state["recommendations"] = []

        cards = self._flatten(data)
        if not cards:
            return await self.handle_no_matches(parsed, args, data)

        top = cards[0]
        alternatives = _pick_alternatives(cards, top, 3)
        add_args: dict[str, Any] = {"dish_id": top["dish_id"], "quantity": parsed.quantity}
        if parsed.budget_explicit:
            add_args["budget_cap"] = parsed.budget
        add = await self.ctx.call_tool("add_to_cart", add_args)
        if not add["ok"]:
            return await self.handle_add_failure_pending(add, top["dish_id"], parsed.quantity, "add", add_args.get("budget_cap"), top)

        self.state["last_added_dish_id"] = top["dish_id"]
        self.state["last_restaurant_id"] = (top.get("restaurant") or {}).get("id")
        self.state["last_cuisine"] = (top.get("restaurant") or {}).get("cuisine")
        self.state["last_explicit_budget"] = parsed.budget if parsed.budget_explicit else None
        self.state["budget_override_consented"] = False
        self.state["recommendations"] = [_trim_card(c) for c in cards[:6]]

        why = self.build_why(parsed, top)
        qty_prefix = f"{parsed.quantity} × " if parsed.quantity > 1 else ""
        restaurant = top.get("restaurant") or {}
        lead = (
            f"Here's my pick: **{top['name']}** from **{restaurant.get('name', '')}** ({restaurant.get('cuisine', '')}, {restaurant.get('city', '')}) — "
            f"{fmt_inr(top['price'])}, spice level {top['spice_level']}/5, rated {top['rating']}/5, about {top['eta_minutes']} min to your door."
            + (f" {why}" if why else "")
            + f"\n\nI've added {qty_prefix}**{top['name']}** to your cart."
        )
        if alternatives:
            alt_text = "; ".join(
                f"**{a['name']}** at {(a.get('restaurant') or {}).get('name', '')} ({fmt_inr(a['price'])}, ~{a['eta_minutes']} min)" for a in alternatives
            )
            lead += f"\n\nOther good options: {alt_text}. Just say \"add the second one\" if you'd prefer one of those."
        return await self.preview_and_ask(lead)

    def build_why(self, parsed: ParsedRequest, top: dict[str, Any]) -> str:
        parts: list[str] = []
        profile = self.ctx.user
        if top.get("veg_type") == "veg":
            parts.append("Jain-friendly vegetarian" if (top.get("jain_friendly") and (profile.get("diet") == "jain" or parsed.diet == "jain")) else "vegetarian")
        allergens = list(dict.fromkeys([*(profile.get("allergens") or []), *parsed.text_allergens]))
        if allergens:
            parts.append("free of " + " & ".join(a.replace("_", " ") for a in allergens))
        if parsed.min_spice is not None:
            parts.append(f"spicy enough for you (level {top['spice_level']}/5)")
        if parsed.light:
            parts.append("on the lighter side")
        if parsed.budget is not None and top.get("total_for_one") is not None and float(top["total_for_one"]) <= float(parsed.budget) + 1e-9:
            parts.append(f"the all-in cost ({fmt_inr(top['total_for_one'])}) stays within your {fmt_inr(parsed.budget)} budget")
        if parsed.max_eta_minutes is not None:
            parts.append(f"it arrives in about {top['eta_minutes']} min, within your {parsed.max_eta_minutes}-minute limit")
        if not parts:
            return ""
        return "It's " + ", ".join(parts) + "."

    async def handle_no_matches(self, parsed: ParsedRequest, args: dict[str, Any], data: dict[str, Any]) -> str:
        city = self.city()
        profile = self.ctx.user
        allergens = parsed.text_allergens or list(profile.get("allergens") or [])
        allergen_text = " and ".join(a.replace("_", " ") for a in allergens)
        safety_clause = f" that's safe for your {allergen_text} allergy" if allergen_text else ""
        budget_clause = f" within {fmt_inr(parsed.budget)} all-in" if parsed.budget is not None else ""
        eta_clause = f" that arrives in {parsed.max_eta_minutes} minutes" if parsed.max_eta_minutes is not None else ""
        diet_clause = " that is Jain-friendly" if (parsed.diet == "jain" or profile.get("diet") == "jain") else ""

        if parsed.dish_query:
            explanation = (
                f"I couldn't find a **{parsed.dish_query}** in {city}{safety_clause}{diet_clause}{budget_clause}{eta_clause}. "
                + (f"If it typically contains {allergen_text}, I won't add it — your safety comes first." if allergen_text else "Nothing on the menu matched all of your filters, so I haven't added anything.")
            )
        elif parsed.cuisine == "Desserts" or parsed.wants_sweet:
            explanation = (
                f"I couldn't find any desserts in {city}{safety_clause}{diet_clause}{budget_clause}{eta_clause}. "
                + (f"Every dessert I checked either contains {allergen_text} or doesn't fit your filters." if allergen_text else "Nothing on the dessert menus matched all of your filters.")
            )
        elif parsed.cuisine:
            explanation = (
                f"I couldn't find any {parsed.cuisine} dishes in {city}{safety_clause}{diet_clause}{budget_clause}{eta_clause}. "
                + (f"Every option I checked either contains {allergen_text} or doesn't fit your profile, so I haven't added anything." if allergen_text else "Nothing matched all of your filters, so I haven't added anything.")
            )
        else:
            explanation = f"I couldn't find anything in {city}{safety_clause}{diet_clause}{budget_clause}{eta_clause}{' that is light enough' if parsed.light else ''}. I haven't added anything to your cart."

        blocked = data.get("blocked_matches") or []
        if blocked and (parsed.dish_query or parsed.cuisine):
            b = blocked[0]
            reason = (b.get("reasons") or [""])[0]
            explanation += f" For example, **{b['name']}** at {(b.get('restaurant') or {}).get('name', 'a restaurant')} isn't safe for you: {reason}"

        near = data.get("near_misses") or []
        if near and parsed.budget is not None:
            cheapest = min(near, key=lambda n: n.get("total_for_one") or 0)
            explanation += f" The closest match, **{cheapest['name']}**, comes to {fmt_inr(cheapest.get('total_for_one'))} all-in — above your {fmt_inr(parsed.budget)} limit."

        self.state["recommendations"] = []
        if parsed.cuisine == "Desserts" or parsed.wants_sweet:
            return await self.finish(
                explanation + " I haven't added anything to your cart. Would you like me to look for something else — maybe a lighter meal or a different cuisine — or relax the budget?"
            )

        # Offer safe alternatives (never automatically added or ordered). First try to keep the main
        # ingredient the user asked for (e.g. "paneer" for "paneer biryani", "chicken" for "chicken biryani"),
        # then fall back to any safe dish that fits the remaining constraints.
        relaxed = dict(args)
        for key in ("q", "cuisine", "min_spice", "max_spice", "light"):
            relaxed.pop(key, None)
        alt_cards: list[dict[str, Any]] = []
        if parsed.dish_query:
            keyword = next((tok for tok in re.split(r"\s+", parsed.dish_query) if tok in ("paneer", "chicken", "prawn", "fish", "egg", "dosa", "idli", "vada")), None)
            if keyword:
                kw_res = await self.ctx.call_tool("search_restaurants", {**relaxed, "q": keyword})
                if kw_res["ok"]:
                    alt_cards = self._flatten(kw_res["data"])
        if not alt_cards:
            alt_res = await self.ctx.call_tool("search_restaurants", relaxed)
            if alt_res["ok"]:
                alt_cards = self._flatten(alt_res["data"])
        alts = _pick_alternatives(alt_cards, None, 3) if alt_cards else []
        if alts:
            self.state["recommendations"] = [_trim_card(c) for c in alts]
            self.state["last_explicit_budget"] = parsed.budget if parsed.budget_explicit else None
            lines = "\n".join(
                f"• **{a['name']}** at {(a.get('restaurant') or {}).get('name', '')} — {fmt_inr(a['price'])}, {('veg' if a.get('veg_type') == 'veg' else 'egg' if a.get('veg_type') == 'egg' else 'non-veg')}, spice {a['spice_level']}/5, ~{a['eta_minutes']} min"
                for a in alts
            )
            return await self.finish(
                explanation + "\n\nI haven't added anything to your cart, but here are safe alternatives that do fit your profile:\n" + lines + "\n\nWould you like me to add one of these instead?"
            )
        return await self.finish(explanation + " I haven't added anything to your cart. Would you like to adjust the budget, delivery time or cuisine?")

    # ── preview + confirmation question ────────────────────────────────────────
    async def preview_and_ask(self, lead: str, *, accept_budget_override: bool = False) -> str:
        args: dict[str, Any] = {}
        if accept_budget_override:
            args["accept_budget_override"] = True
        res = await self.ctx.call_tool("preview_order", args)
        if not res["ok"]:
            err = res.get("error") or {}
            code = err.get("code", "")
            if code == "BUDGET_EXCEEDED":
                details = err.get("details") or {}
                self.state["pending_preview_budget_override"] = True
                return await self.finish(
                    f"{lead}\n\nI couldn't prepare the preview: the total is {fmt_inr(details.get('total'))}, which is {fmt_inr(details.get('over_by'))} over your {fmt_inr(details.get('budget_cap'))} budget. "
                    "Would you like me to swap something for a cheaper option, or do you want to go ahead above budget? Reply **\"yes, go ahead above budget\"** to override, or tell me what to change."
                )
            return await self.finish(f"{lead}\n\nI couldn't prepare the order preview: {err.get('message', 'unknown error')}")

        p = res["data"]
        self.state["pending_preview_budget_override"] = False
        items = "\n".join(f"• {i['quantity']} × {i['name']} — {fmt_inr(i['line_total'])}" for i in p.get("items", []))
        t = p.get("totals") or {}
        addr = p.get("delivery_address") or p.get("address") or {}
        mins = max(1, round(int(p.get("expires_in_seconds") or 300) / 60))
        summary = (
            f"\n\n**Order preview — {p.get('restaurant', {}).get('name', '')}**\n{items}\n"
            f"Subtotal {fmt_inr(t.get('subtotal'))} + GST {fmt_inr(t.get('tax'))} + packaging {fmt_inr(t.get('packaging_fee'))} + delivery {fmt_inr(t.get('delivery_fee'))} = **{fmt_inr(t.get('total'))}**\n"
            f"Deliver to: {addr.get('line1', '')}, {addr.get('city', '')} · ETA ~{p.get('eta_minutes')} min\n"
        )
        if p.get("high_value"):
            summary += f"Note: this total is above {fmt_inr(p.get('high_value_threshold', settings.HIGH_VALUE_THRESHOLD))}, so I'll ask you to confirm once more after your first yes.\n"
        if (p.get("budget") or {}).get("over_budget"):
            summary += f"Note: this is above your {fmt_inr((p.get('budget') or {}).get('cap'))} budget — placing it needs your explicit go-ahead.\n"
        summary += f'\nShall I place the order? Reply **"yes"** within {mins} minutes to confirm, or tell me what you\'d like to change.'
        return await self.finish(lead + summary)


async def run_local_agent(ctx: AgentContext) -> str:
    return await LocalPlanner(ctx).run()
