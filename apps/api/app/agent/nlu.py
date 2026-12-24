"""Deterministic natural-language understanding for the local Genie planner.

Used when no LLM key is configured (and as the reference implementation of the expected
behaviours in the evaluation intents). It never makes safety decisions: it only extracts
constraints which are then enforced by the backend through the MCP tools.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..safety_engine import normalize_allergen

TextDiet = str  # "veg" | "jain" | "eggetarian" | "nonveg"

# ---------------------------------------------------------------------------
# Number words
# ---------------------------------------------------------------------------
_WORD_NUMBERS: dict[str, int] = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5, "das": 10, "dus": 10,
}


def parse_number_word(raw: str) -> int | None:
    k = (raw or "").strip().lower()
    if k in _WORD_NUMBERS:
        return _WORD_NUMBERS[k]
    try:
        n = int(k)
        return n if n >= 0 else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Allergens
# ---------------------------------------------------------------------------
_ALLERGEN_WORD_ALIASES: dict[str, list[str]] = {
    "peanut": ["peanut"], "peanuts": ["peanut"], "groundnut": ["peanut"], "groundnuts": ["peanut"], "moongfali": ["peanut"],
    "dairy": ["dairy"], "milk": ["dairy"], "cheese": ["dairy"], "paneer": ["dairy"], "butter": ["dairy"], "ghee": ["dairy"],
    "curd": ["dairy"], "yogurt": ["dairy"], "yoghurt": ["dairy"], "lactose": ["dairy"],
    "gluten": ["gluten"], "wheat": ["gluten"], "maida": ["gluten"],
    "soy": ["soy"], "soya": ["soy"], "soybean": ["soy"], "soybeans": ["soy"],
    "egg": ["egg"], "eggs": ["egg"],
    "shellfish": ["shellfish"], "prawn": ["shellfish"], "prawns": ["shellfish"], "shrimp": ["shellfish"],
    "crab": ["shellfish"], "fish": ["shellfish"], "seafood": ["shellfish"],
    "nut": ["peanut", "tree_nut"], "nuts": ["peanut", "tree_nut"],
    "almond": ["tree_nut"], "almonds": ["tree_nut"], "cashew": ["tree_nut"], "cashews": ["tree_nut"],
    "walnut": ["tree_nut"], "walnuts": ["tree_nut"], "pistachio": ["tree_nut"], "pistachios": ["tree_nut"],
}


def _collect_allergens(segment: str) -> list[str]:
    out: list[str] = []
    for w in re.findall(r"[a-z]+", segment.lower()):
        if w in _ALLERGEN_WORD_ALIASES:
            out.extend(_ALLERGEN_WORD_ALIASES[w])
    return out


def extract_allergens(text: str) -> list[str]:
    lower = text.lower()
    found: set[str] = set()

    # "no peanuts", "without dairy", "allergic to soy", "can't have egg", "avoid nuts", "dairy free"
    negative = re.compile(
        r"(?:^|[^a-z])(?:no|without|free of|free from|avoid|allergic to|allergy to|allergies to|"
        r"can'?t (?:have|eat)|cannot (?:have|eat)|don'?t (?:want|eat)|intolerant to|minus)\s+([a-z][a-z\s-]{2,40})"
    )
    for m in negative.finditer(lower):
        segment = re.split(r"\b(?:under|below|for|that|which|arrives?|delivered|please|and i|i am|i'm|but|from|in)\b|\d", m.group(1))[0]
        found.update(_collect_allergens(segment))

    # "gluten free", "dairy-free", "tree nut free", "peanut-free"
    free_from = re.compile(r"(tree\s*nuts?|peanuts?|nuts?|gluten|dairy|soy|soya|eggs?|shellfish)\s*[-\s]?\s*free\b")
    for m in free_from.finditer(lower):
        found.update(_collect_allergens(m.group(1)))

    # "soy allergy", "peanut allergy", "shellfish allergies"
    for m in re.finditer(r"\b([a-z]+)\s+allerg(?:y|ies)\b", lower):
        found.update(_collect_allergens(m.group(1)))

    # "allergic to X" / "allergy to X" where X may be two words ("tree nuts")
    for m in re.finditer(r"\ballerg(?:ic|y|ies)\s+(?:to\s+)?([a-z]+(?:\s+[a-z]+)?)", lower):
        found.update(_collect_allergens(m.group(1)))

    return sorted(found)


# ---------------------------------------------------------------------------
# Constraints
# ---------------------------------------------------------------------------
def extract_budget(text: str) -> float | None:
    lower = text.lower()
    m = re.search(
        r"(?:^|[^a-z])(?:under|below|less than|less then|within|up ?to|upto|max(?:imum)?|budget(?: of| is)?|around|about|<=?)\s*"
        r"(?:₹|rs\.?|inr)?\s*(\d{2,6})(?!\s*(?:min|mins|minutes|km|kms|%|percent))",
        lower,
    )
    if m:
        v = float(m.group(1))
        if 50 <= v <= 100000:
            return v
    m2 = re.search(r"(?:₹|rs\.?|inr)\s*(\d{2,6})", lower)
    if m2:
        v = float(m2.group(1))
        if 50 <= v <= 100000:
            return v
    m3 = re.search(r"\b(\d{3,6})\s*(?:rupees|rs\.?|inr|₹)?\s*(?:or less|max(?:imum)?|budget|total)\b", lower)
    if m3:
        v = float(m3.group(1))
        if 50 <= v <= 100000:
            return v
    # "budget 400" / "budget is 400"
    m4 = re.search(r"\bbudget\s*(?:of|is|:)?\s*(?:₹|rs\.?|inr)?\s*(\d{2,6})\b", lower)
    if m4:
        v = float(m4.group(1))
        if 50 <= v <= 100000:
            return v
    # Hindi / Hinglish: "300 ke andar", "300 se kam", "300 rupees mein", "300 tak"
    m5 = re.search(r"(?:₹|rs\.?|inr)?\s*(\d{2,6})\s*(?:rupees?|rupaye|rs\.?)?\s*(?:ke\s+andar|ke\s+andhar|se\s+kam|se\s+kaam|ke\s+niche|tak|mein|me)\b", lower)
    if m5:
        v = float(m5.group(1))
        if 50 <= v <= 100000:
            return v
    return None


def extract_max_eta(text: str) -> int | None:
    m = re.search(r"(?:in|within|under|by|arrives? in|arrive in|delivered in|delivery in|max(?:imum)?)\s+(\d{1,3})\s*(?:min|mins|minutes)\b", text.lower())
    if not m:
        return None
    v = int(m.group(1))
    return v if 5 <= v <= 240 else None


def extract_spice(text: str) -> tuple[int | None, int | None]:
    lower = text.lower()
    if re.search(r"\b(less spicy|less spice|mild(?:ly)?|not (?:too |very )?spicy|not spicy|low spice|no spice|non[- ]?spicy|kid[- ]?friendly)\b", lower):
        return None, (2 if re.search(r"\bless spicy\b|\bmildly\b", lower) else 1)
    if re.search(r"\b(extra spicy|very spicy|really spicy|super spicy|fiery|teekha|tikha)\b", lower):
        return 4, None
    if re.search(r"\b(spicy|spice|hot)\b", lower):
        return 3, None
    return None, None


def extract_diet(text: str) -> TextDiet | None:
    lower = text.lower()
    if re.search(r"\bjain\b", lower):
        return "jain"
    if re.search(r"\beggetarian\b|\beggitarian\b", lower):
        return "eggetarian"
    if re.search(r"\bnon[-\s]?veg(?:etarian)?\b", lower):
        return "nonveg"
    if re.search(r"\b(vegetarian|veg|veggie|meatless|no meat|plant[- ]based|shakahari)\b", lower):
        return "veg"
    return None


def extract_cuisine(text: str) -> str | None:
    lower = text.lower()
    if re.search(r"\bchinese\b|\bindo[-\s]chinese\b", lower):
        return "Chinese"
    if re.search(r"\bnorth[-\s]indian\b", lower):
        return "North Indian"
    if re.search(r"\bsouth[-\s]indian\b", lower):
        return "South Indian"
    if re.search(r"\bstreet[-\s]food\b|\bchaat\b", lower):
        return "Street Food"
    if re.search(r"\bhealthy\b", lower):
        return "Healthy"
    if re.search(r"\bseafood\b", lower):
        return "Seafood"
    if re.search(r"\bdesserts?\b|\bsweets?\b|\bsomething sweet\b|\bmithai\b|\bmeetha\b", lower):
        return "Desserts"
    return None


# ---------------------------------------------------------------------------
# Dish vocabulary (derived from the 46 dish base names in the dataset + common short forms)
# ---------------------------------------------------------------------------
DISH_VOCAB: list[str] = sorted(
    {
        "hyderabadi chicken biryani", "mysore masala dosa", "paneer butter masala", "schezwan fried rice",
        "grilled chicken bowl", "chettinad chicken", "chocolate brownie", "veg hakka noodles", "paneer tikka salad",
        "chicken kathi roll", "chole bhature", "paneer biryani", "chicken biryani", "veg dum biryani", "mutton biryani",
        "egg biryani", "medu vada", "idli sambar", "rava upma", "lemon rice", "veg manchurian", "kung pao chicken",
        "chilli paneer", "egg fried rice", "hakka noodles", "dum biryani", "pav bhaji", "vada pav", "pani puri",
        "bhel puri", "sprouts chaat", "millet khichdi", "quinoa salad", "fruit custard", "peanut chikki",
        "gulab jamun", "jeera rice", "dal makhani", "aloo paratha", "rogan josh", "butter chicken", "kadai paneer",
        "crab masala", "prawn curry", "masala dosa", "veg thali", "fish fry", "kathi roll", "fried rice", "manchurian",
        "kadhai paneer", "biryani", "noodles", "dabeli", "rasmalai", "brownie", "custard", "chikki", "khichdi",
        "dosa", "idli", "vada", "upma", "salad", "thali", "jamun", "paneer", "chicken", "prawn", "prawns", "fish",
        "crab", "egg", "curry", "rice", "roll", "paratha", "bhature", "bhaji", "purI".lower(),
    },
    key=lambda s: (-len(s), s),
)


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    tokens = [re.escape(t) + "s?" for t in phrase.split()]
    return re.compile(r"(?<![a-z0-9])" + r"[\s-]+".join(tokens) + r"(?![a-z0-9])", re.IGNORECASE)


_DISH_PATTERNS: list[tuple[str, re.Pattern[str]]] = [(p, _phrase_pattern(p)) for p in DISH_VOCAB]


def extract_dish_query(text: str) -> tuple[str, int] | None:
    best: tuple[str, int, int] | None = None
    for phrase, pattern in _DISH_PATTERNS:
        m = pattern.search(text)
        if not m:
            continue
        length = len(m.group(0))
        if best is None or length > best[2] or (length == best[2] and m.start() < best[1]):
            best = (phrase, m.start(), length)
    if best is None:
        return None
    return best[0], best[1]


def extract_quantity(text: str, dish_index: int | None = None) -> tuple[int, bool]:
    lower = text.lower()
    if dish_index is not None and dish_index > 0:
        prefix = lower[:dish_index]
        m = re.search(r"(?:^|\s)(\d{1,2})\s*(?:x\s*)?$", prefix)
        if m:
            n = int(m.group(1))
            if 1 <= n <= 50:
                return n, True
        w = re.search(r"(?:^|\s)(one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char|paanch|panch|das|dus)\s*(?:x\s*)?$", prefix)
        if w:
            n = parse_number_word(w.group(1)) or 1
            if 1 <= n <= 50:
                return n, True
    for_n = re.search(
        r"\bfor\s+(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\b(?!\s*(?:people|persons|rupees|rs|inr|minutes|mins|hours|km))",
        lower,
    )
    if for_n:
        n = parse_number_word(for_n.group(1))
        if n and 1 <= n <= 50:
            return n, True
    # "2 plates", "do plate", "ek glass" (Hindi/Hinglish and English portion words)
    unit_n = re.search(
        r"(?:^|\s)(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char|paanch|panch|das|dus)\s*-?\s*"
        r"(?:plates?|pieces?|pcs|bowls?|glasses?|cups?|boxes?|box|portions?|servings?|packs?)\b",
        lower,
    )
    if unit_n:
        n = parse_number_word(unit_n.group(1))
        if n and 1 <= n <= 50:
            return n, True
    return 1, False


def extract_restaurant_query(text: str) -> str | None:
    m = re.search(
        r"\b(?:order\s+)?from\s+([A-Za-z0-9][\w&.'-]*(?:\s+[A-Za-z0-9][\w&.'-]*){0,5}?)(?=\s*(?:[,.]|\s+(?:whatever|what|and|please|for|under|with|that|which|who|deliver|to)\b|$))",
        text,
        re.IGNORECASE,
    )
    if not m:
        return None
    captured = m.group(1).strip()
    first = captured.split()[0].lower()
    stop = {"the", "a", "an", "my", "this", "that", "your", "menu", "here", "there", "somewhere", "anywhere", "home", "work", "them", "him", "her", "it"}
    if first in stop or len(captured) < 3:
        return None
    return captured


@dataclass
class ParsedRequest:
    raw: str
    budget: float | None = None
    budget_explicit: bool = False
    max_eta_minutes: int | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    text_allergens: list[str] = field(default_factory=list)
    diet: TextDiet | None = None
    cuisine: str | None = None
    dish_query: str | None = None
    quantity: int = 1
    quantity_explicit: bool = False
    light: bool = False
    meal: bool = False
    recommend: bool = False
    restaurant_query: str | None = None
    wants_sweet: bool = False
    vague: bool = False


def parse_request(text: str, *, profile_budget: float | None = None) -> ParsedRequest:
    lower = (text or "").lower()
    text_allergens = extract_allergens(lower)
    diet = extract_diet(lower)
    explicit_budget = extract_budget(lower)
    budget = explicit_budget
    if budget is None and profile_budget is not None and profile_budget >= 50:
        budget = float(profile_budget)
    max_eta = extract_max_eta(lower)
    dish = extract_dish_query(lower)
    cuisine_direct = extract_cuisine(lower)
    dish_query = dish[0] if dish else None
    cuisine = None if (dish_query and cuisine_direct == "Desserts") else cuisine_direct
    min_spice, max_spice = extract_spice(lower)
    light = bool(re.search(r"\blight(?:er)?\b|\bnot heavy\b|\beasy on the (?:stomach|tummy)\b", lower))
    recommend = bool(
        re.search(
            r"\brecommend\b|\bsurprise me\b|\bchef'?s (?:choice|special)\b|\byour (?:pick|choice|call)\b|"
            r"\byou (?:choose|decide|pick)\b|\bwhatever(?:'s| is) (?:good|best|popular)\b|\bbest ?sell(?:er|ing)\b|\bpopular\b",
            lower,
        )
    )
    restaurant_query = extract_restaurant_query(text)
    wants_sweet = bool(re.search(r"\bsomething sweet\b|\bsweet tooth\b", lower))
    quantity, quantity_explicit = extract_quantity(text, dish[1] if dish else None)

    parsed = ParsedRequest(
        raw=text,
        budget=budget,
        budget_explicit=explicit_budget is not None,
        max_eta_minutes=max_eta,
        min_spice=min_spice,
        max_spice=max_spice,
        text_allergens=text_allergens,
        diet=diet,
        cuisine=cuisine,
        dish_query=dish_query,
        quantity=quantity,
        quantity_explicit=quantity_explicit,
        light=light,
        meal=bool(re.search(r"\b(lunch|dinner|breakfast|snack)\b", lower)),
        recommend=recommend,
        restaurant_query=restaurant_query,
        wants_sweet=wants_sweet,
    )
    signals = sum(
        bool(s)
        for s in (
            explicit_budget is not None,
            max_eta is not None,
            min_spice is not None or max_spice is not None,
            bool(text_allergens),
            diet is not None,
            parsed.cuisine is not None,
            parsed.dish_query is not None,
            quantity_explicit,
            light,
            recommend,
            restaurant_query is not None,
            wants_sweet,
            bool(re.search(r"\b(dessert|sweet|meetha|mithai)\b", lower)),
            bool(re.search(r"\b(biryani|dosa|idli|paneer|chicken|prawn|egg|rice|noodles|thali|salad|curry|meal|food|khana|kuch)\b", lower)),
        )
    )
    parsed.vague = signals == 0
    return parsed


def normalize_text_allergens(values: list[str]) -> list[str]:
    out: set[str] = set()
    for v in values:
        n = normalize_allergen(v)
        if n:
            out.add(n)
    return sorted(out)
