"""Twiggy Food Safety Shield.

Central, deterministic safety engine used by every cart mutation, order preview and order
placement. The LLM / MCP client can never override these decisions: they run in backend code
against structured dish fields, never against dish names or free text.

Rules
-----
VEG          only dishes with veg_type == "veg"
JAIN         only dishes with veg_type == "veg" AND jain_friendly is True
EGGETARIAN   veg_type in {"veg", "egg"} (non-veg rejected)
NONVEG       no diet restriction, still subject to allergens

Allergens
---------
* Structured lists only. Name text is never inspected to infer safety.
* A user allergen that intersects the dish allergen list rejects the dish (ALLERGEN_CONFLICT).
* Missing / null / malformed allergen data is *unverified*: the dish is rejected with
  ALLERGEN_UNVERIFIED and is never shown as allergen-free.
* An empty list is verified allergen information (the dataset's representation of "none").
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Protocol, Sequence

DIETS: tuple[str, ...] = ("veg", "jain", "eggetarian", "nonveg")
DIET_STRICTNESS: dict[str, int] = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}
KNOWN_ALLERGENS: tuple[str, ...] = ("dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut")

_ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut", "peanuts": "peanut", "groundnut": "peanut", "moongfali": "peanut",
    "tree_nut": "tree_nut", "tree_nuts": "tree_nut", "treenut": "tree_nut", "tree nut": "tree_nut",
    "tree nuts": "tree_nut", "nuts": "tree_nut", "nut": "tree_nut", "almond": "tree_nut",
    "almonds": "tree_nut", "cashew": "tree_nut", "cashews": "tree_nut", "walnut": "tree_nut",
    "walnuts": "tree_nut", "pistachio": "tree_nut",
    "dairy": "dairy", "milk": "dairy", "lactose": "dairy", "paneer": "dairy", "cheese": "dairy",
    "gluten": "gluten", "wheat": "gluten", "maida": "gluten",
    "soy": "soy", "soya": "soy", "soybean": "soy", "soybeans": "soy",
    "egg": "egg", "eggs": "egg", "shellfish": "shellfish", "shell_fish": "shellfish",
    "crustacean": "shellfish", "crustaceans": "shellfish", "prawn": "shellfish", "prawns": "shellfish",
    "shrimp": "shellfish", "crab": "shellfish",
}

CODE_LABELS: dict[str, str] = {
    "DIET_CONFLICT": "diet conflict",
    "ALLERGEN_CONFLICT": "allergen conflict",
    "ALLERGEN_UNVERIFIED": "allergen information unverified",
    "DIET_UNVERIFIED": "diet information unverified",
    "DISH_DATA_INVALID": "invalid dish data",
}


def normalize_allergen(raw: str) -> str:
    """Normalise an allergen label to the dataset vocabulary (unknown labels kept, normalised)."""
    text = str(raw or "").strip().lower().replace("-", " ").replace("_", " ")
    text = " ".join(text.split())
    if text in _ALLERGEN_ALIASES:
        return _ALLERGEN_ALIASES[text]
    underscored = text.replace(" ", "_")
    if underscored in _ALLERGEN_ALIASES:
        return _ALLERGEN_ALIASES[underscored]
    return underscored


def normalize_allergens(values: Iterable[str] | None) -> list[str]:
    if not values:
        return []
    return sorted({normalize_allergen(v) for v in values if str(v or "").strip()})


def strictest_diet(*diets: str | None) -> str:
    """Return the strictest (most restrictive) of the given diets. None / unknown ignored."""
    present = [d for d in diets if d in DIET_STRICTNESS]
    if not present:
        return "nonveg"
    return max(present, key=lambda d: DIET_STRICTNESS[d])


class DishLike(Protocol):
    id: str
    name: str
    veg_type: str | None
    jain_friendly: bool | None
    allergens: Any
    spice_level: int | None


@dataclass(frozen=True)
class SafetyProfile:
    diet: str = "nonveg"
    allergens: tuple[str, ...] = ()

    @classmethod
    def build(cls, diet: str | None, allergens: Sequence[str] | None) -> "SafetyProfile":
        d = diet if diet in DIETS else "nonveg"
        return cls(diet=d, allergens=tuple(normalize_allergens(allergens)))


@dataclass
class SafetyVerdict:
    safe: bool
    codes: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    matched_allergens: list[str] = field(default_factory=list)
    unverified: bool = False

    @property
    def primary_code(self) -> str | None:
        return self.codes[0] if self.codes else None

    def as_dict(self) -> dict[str, Any]:
        return {
            "safe": self.safe,
            "codes": self.codes,
            "reasons": self.reasons,
            "matched_allergens": self.matched_allergens,
            "unverified": self.unverified,
        }


def _allergen_checked(dish: DishLike) -> tuple[bool, list[str]]:
    """Return (verified, normalised allergens). Anything other than a list of strings is unverified."""
    raw = getattr(dish, "allergens", None)
    if not isinstance(raw, (list, tuple)):
        return False, []
    normalized: list[str] = []
    for entry in raw:
        if not isinstance(entry, str) or not entry.strip():
            return False, []
        normalized.append(normalize_allergen(entry))
    return True, sorted(set(normalized))


def inspect_dish(dish: DishLike, profile: SafetyProfile) -> SafetyVerdict:
    """Evaluate one dish against a user's safety profile. Deterministic and side-effect free."""
    codes: list[str] = []
    reasons: list[str] = []
    matched: list[str] = []
    unverified = False

    veg_type = getattr(dish, "veg_type", None)
    jain_flag = getattr(dish, "jain_friendly", None)

    if veg_type not in ("veg", "egg", "nonveg"):
        codes.append("DIET_UNVERIFIED")
        unverified = True
        reasons.append("The dish's dietary type is missing, so Genie cannot confirm it is safe for you.")
    elif profile.diet == "veg" and veg_type != "veg":
        codes.append("DIET_CONFLICT")
        reasons.append("This dish is not vegetarian (it contains egg or meat).")
    elif profile.diet == "jain" and veg_type != "veg":
        codes.append("DIET_CONFLICT")
        reasons.append("This dish is not vegetarian, so it is not Jain-friendly.")
    elif profile.diet == "jain" and jain_flag is not True:
        codes.append("DIET_CONFLICT")
        reasons.append("This dish is not marked Jain-friendly (it may contain root vegetables or onions/garlic).")
    elif profile.diet == "eggetarian" and veg_type == "nonveg":
        codes.append("DIET_CONFLICT")
        reasons.append("This dish contains meat or seafood, which is outside an eggetarian diet.")

    verified, dish_allergens = _allergen_checked(dish)
    if not verified:
        codes.append("ALLERGEN_UNVERIFIED")
        unverified = True
        reasons.append("Allergen information for this dish is missing or uncertain, so it is treated as unverified and excluded.")
    else:
        for allergen in profile.allergens:
            if allergen in dish_allergens:
                matched.append(allergen)
        if matched:
            codes.append("ALLERGEN_CONFLICT")
            labels = ", ".join(a.replace("_", " ") for a in matched)
            reasons.append(f"This dish contains {labels}, which is on your allergen list.")

    return SafetyVerdict(
        safe=not codes,
        codes=codes,
        reasons=reasons,
        matched_allergens=matched,
        unverified=unverified,
    )


def is_dish_safe(dish: DishLike, profile: SafetyProfile) -> bool:
    return inspect_dish(dish, profile).safe


def validate_dish(dish: DishLike, profile: SafetyProfile) -> None:
    """Raise DietConflict / AllergenConflict with a clear explanation if the dish is unsafe."""
    verdict = inspect_dish(dish, profile)
    if verdict.safe:
        return
    detail = {
        "dish_id": getattr(dish, "id", None),
        "dish_name": getattr(dish, "name", None),
        "reasons": verdict.reasons,
        "matched_allergens": verdict.matched_allergens,
    }
    if "ALLERGEN_UNVERIFIED" in verdict.codes:
        raise AllergenUnverifiedError("ALLERGEN_UNVERIFIED", verdict.reasons[0], detail, verdict)
    if "ALLERGEN_CONFLICT" in verdict.codes:
        raise AllergenConflictError("ALLERGEN_CONFLICT", verdict.reasons[0], detail, verdict)
    if "DIET_CONFLICT" in verdict.codes:
        raise DietConflictError("DIET_CONFLICT", verdict.reasons[0], detail, verdict)
    raise DietConflictError("DISH_DATA_INVALID", verdict.reasons[0] if verdict.reasons else "Unsafe dish data", detail, verdict)


def validate_cart(lines: Sequence[tuple[DishLike, int]], profile: SafetyProfile) -> list[dict[str, Any]]:
    """Re-validate every line of a cart. Returns a list of violations (empty == safe)."""
    violations: list[dict[str, Any]] = []
    for dish, quantity in lines:
        verdict = inspect_dish(dish, profile)
        if not verdict.safe:
            violations.append(
                {
                    "dish_id": dish.id,
                    "dish_name": dish.name,
                    "quantity": quantity,
                    "codes": verdict.codes,
                    "reasons": verdict.reasons,
                    "matched_allergens": verdict.matched_allergens,
                }
            )
    return violations


def validate_budget(total: float, budget_cap: float | None, *, overridden: bool = False) -> dict[str, Any] | None:
    """Return a budget violation when a cap is set and the total exceeds it without renewed consent."""
    if budget_cap is None or total <= budget_cap + 1e-9:
        return None
    if overridden:
        return None
    return {
        "code": "BUDGET_EXCEEDED",
        "message": (
            f"Order total Rs {total:.2f} exceeds your stated budget of Rs {budget_cap:.2f}. "
            "Confirm explicitly to proceed above budget."
        ),
        "budget_cap": budget_cap,
        "total": total,
        "over_by": round(total - budget_cap, 2),
    }


def safety_summary(profile: SafetyProfile, dish_count: int) -> dict[str, Any]:
    return {
        "status": "safe",
        "diet": profile.diet,
        "allergens_checked": list(profile.allergens),
        "dishes_checked": dish_count,
        "engine": "twiggy-safety-engine",
        "rules_version": "1.0",
    }


# ---------------------------------------------------------------------------
# Exceptions (subclasses of a common base; routers map them into the API envelope)
# ---------------------------------------------------------------------------
class SafetyError(Exception):
    code = "SAFETY_VIOLATION"
    status_code = 409

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None, verdict: SafetyVerdict | None = None) -> None:
        super().__init__(message)
        self.code = code or self.code
        self.message = message
        self.details = details or {}
        self.verdict = verdict


class AllergenConflictError(SafetyError):
    code = "ALLERGEN_CONFLICT"


class AllergenUnverifiedError(SafetyError):
    code = "ALLERGEN_UNVERIFIED"


class DietConflictError(SafetyError):
    code = "DIET_CONFLICT"
