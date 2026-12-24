"""Reliable, idempotent dataset import / reseed.

Usage (from repo root, with the project venv):
    python scripts/seed.py              # upsert dataset records (safe to re-run)
    python scripts/seed.py --reset      # wipe catalog + commerce tables, then re-import
    python scripts/seed.py --create-tables   # dev convenience: create schema via SQLAlchemy (no Alembic)

The original dataset JSON files are the source of truth. IDs (R001-R120, D0001-D3000) and raw
restaurant descriptions are preserved in the database; descriptions are sanitized at read time.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .config import DATA_DIR
from .database import Base, SessionLocal, engine
from .models import (
    Cart,
    CartItem,
    Confirmation,
    Dish,
    Favorite,
    Order,
    OrderEvent,
    OrderItem,
    Restaurant,
)
from .pricing import CITIES

EXPECTED_RESTAURANTS = 120
EXPECTED_DISHES = 3000
_RESTAURANT_ID = re.compile(r"^R\d{3}$")
_DISH_ID = re.compile(r"^D\d{4}$")
_ALLOWED_VEG = {"veg", "egg", "nonveg"}


class DatasetError(ValueError):
    pass


def load_dataset(dataset_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    r_path = dataset_dir / "restaurants.json"
    d_path = dataset_dir / "dishes.json"
    if not r_path.exists() or not d_path.exists():
        raise DatasetError(f"Dataset files not found in {dataset_dir}")
    restaurants = json.loads(r_path.read_text(encoding="utf-8"))
    dishes = json.loads(d_path.read_text(encoding="utf-8"))
    validate_dataset(restaurants, dishes)
    return restaurants, dishes


def validate_dataset(restaurants: list[dict[str, Any]], dishes: list[dict[str, Any]]) -> None:
    if len(restaurants) != EXPECTED_RESTAURANTS:
        raise DatasetError(f"Expected {EXPECTED_RESTAURANTS} restaurants, found {len(restaurants)}")
    if len(dishes) != EXPECTED_DISHES:
        raise DatasetError(f"Expected {EXPECTED_DISHES} dishes, found {len(dishes)}")
    r_ids = [r["id"] for r in restaurants]
    if len(set(r_ids)) != len(r_ids):
        raise DatasetError("Duplicate restaurant IDs")
    for r in restaurants:
        if not _RESTAURANT_ID.match(r["id"]):
            raise DatasetError(f"Unexpected restaurant id {r['id']}")
        if r["city"] not in CITIES:
            raise DatasetError(f"Unknown city {r['city']} on {r['id']}")
        if not isinstance(r["is_open"], bool):
            raise DatasetError(f"is_open must be boolean on {r['id']}")
    r_set = set(r_ids)
    d_ids = [d["id"] for d in dishes]
    if len(set(d_ids)) != len(d_ids):
        raise DatasetError("Duplicate dish IDs")
    for d in dishes:
        if not _DISH_ID.match(d["id"]):
            raise DatasetError(f"Unexpected dish id {d['id']}")
        if d["restaurant_id"] not in r_set:
            raise DatasetError(f"Dish {d['id']} references unknown restaurant {d['restaurant_id']}")
        if d["veg_type"] not in _ALLOWED_VEG:
            raise DatasetError(f"Unexpected veg_type {d['veg_type']} on {d['id']}")
        if not isinstance(d["allergens"], list) or not all(isinstance(a, str) for a in d["allergens"]):
            raise DatasetError(f"Allergens must be a list of strings on {d['id']}")
        if not isinstance(d["jain_friendly"], bool):
            raise DatasetError(f"jain_friendly must be boolean on {d['id']}")


def seed_catalog(dataset_dir: Path = DATA_DIR, *, reset: bool = False) -> dict[str, int]:
    restaurants, dishes = load_dataset(dataset_dir)
    with SessionLocal() as db:
        if reset:
            # Destructive reseed: clears catalogue and all commerce rows that reference it.
            for stmt in (
                delete(CartItem), delete(Cart), delete(Confirmation), delete(OrderEvent), delete(OrderItem),
                delete(Order), delete(Favorite), delete(Dish), delete(Restaurant),
            ):
                db.execute(stmt)
            db.commit()

        r_rows = [
            {
                "id": r["id"], "name": r["name"], "city": r["city"], "cuisine": r["cuisine"],
                "description": r["description"], "lat": float(r["lat"]), "lng": float(r["lng"]),
                "rating": float(r["rating"]), "open_hours": r["open_hours"], "is_open": bool(r["is_open"]),
                "price_band": int(r["price_band"]),
            }
            for r in restaurants
        ]
        d_rows = [
            {
                "id": d["id"], "restaurant_id": d["restaurant_id"], "name": d["name"], "veg_type": d["veg_type"],
                "jain_friendly": bool(d["jain_friendly"]), "spice_level": int(d["spice_level"]),
                "allergens": list(d["allergens"]), "price": d["price"], "prep_minutes": int(d["prep_minutes"]),
                "rating": float(d["rating"]),
            }
            for d in dishes
        ]

        for chunk_start in range(0, len(r_rows), 60):
            chunk = r_rows[chunk_start:chunk_start + 60]
            stmt = pg_insert(Restaurant.__table__).values(chunk)
            stmt = stmt.on_conflict_do_update(index_elements=["id"], set_={c: stmt.excluded[c] for c in chunk[0] if c != "id"})
            db.execute(stmt)
        for chunk_start in range(0, len(d_rows), 250):
            chunk = d_rows[chunk_start:chunk_start + 250]
            stmt = pg_insert(Dish.__table__).values(chunk)
            stmt = stmt.on_conflict_do_update(index_elements=["id"], set_={c: stmt.excluded[c] for c in chunk[0] if c != "id"})
            db.execute(stmt)
        db.commit()

        counts = {
            "restaurants": int(db.scalar(select(func.count()).select_from(Restaurant)) or 0),
            "dishes": int(db.scalar(select(func.count()).select_from(Dish)) or 0),
            "open_restaurants": int(db.scalar(select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(True))) or 0),
        }
    if counts["restaurants"] != EXPECTED_RESTAURANTS or counts["dishes"] != EXPECTED_DISHES:
        raise DatasetError(f"Post-import verification failed: {counts}")
    return counts


def verify_dataset(dataset_dir: Path = DATA_DIR) -> dict[str, Any]:
    """Compare JSON and CSV files and report basic facts without touching the database."""
    import csv

    restaurants, dishes = load_dataset(dataset_dir)
    with (dataset_dir / "restaurants.csv").open(encoding="utf-8", newline="") as fh:
        r_csv = list(csv.DictReader(fh))
    with (dataset_dir / "dishes.csv").open(encoding="utf-8", newline="") as fh:
        d_csv = list(csv.DictReader(fh))
    ids_csv = {r["id"] for r in r_csv}
    d_csv_ids = {d["id"] for d in d_csv}
    return {
        "restaurants_json": len(restaurants),
        "dishes_json": len(dishes),
        "restaurants_csv": len(r_csv),
        "dishes_csv": len(d_csv),
        "restaurant_ids_match_csv": ids_csv == {r["id"] for r in restaurants},
        "dish_ids_match_csv": d_csv_ids == {d["id"] for d in dishes},
        "cities": sorted({r["city"] for r in restaurants}),
        "closed_restaurants": sum(1 for r in restaurants if not r["is_open"]),
        "cuisines": sorted({r["cuisine"] for r in restaurants}),
        "veg_types": {t: sum(1 for d in dishes if d["veg_type"] == t) for t in _ALLOWED_VEG},
        "jain_friendly_dishes": sum(1 for d in dishes if d["jain_friendly"]),
        "allergen_counts": {a: sum(1 for d in dishes if a in d["allergens"]) for a in sorted({a for d in dishes for a in d["allergens"]})},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import the Twiggy Genie v1 dataset into PostgreSQL")
    parser.add_argument("--reset", action="store_true", help="Wipe catalog + commerce rows before importing")
    parser.add_argument("--create-tables", action="store_true", help="Create tables with SQLAlchemy metadata (dev only)")
    parser.add_argument("--dataset-dir", default=str(DATA_DIR))
    parser.add_argument("--verify-files", action="store_true", help="Only verify JSON/CSV dataset files and exit")
    args = parser.parse_args(argv)

    if args.verify_files:
        print(json.dumps(verify_dataset(Path(args.dataset_dir)), indent=2))
        return 0
    if args.create_tables:
        Base.metadata.create_all(engine)
    counts = seed_catalog(Path(args.dataset_dir), reset=args.reset)
    print(f"Dataset imported: {counts['restaurants']} restaurants ({counts['open_restaurants']} open), {counts['dishes']} dishes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
