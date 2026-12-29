"""Idempotent dataset seeding script for Twiggy Genie.

Imports all 120 restaurants and 3,000 dishes from dataset/*.json
without modifying source files or duplicating existing records.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

# Ensure backend/ is importable when running as a standalone script
BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal, init_db  # noqa: E402
from app.models.catalog import Dish, Restaurant  # noqa: E402
from app.services.image_service import get_dish_image_url, get_restaurant_image_url  # noqa: E402


def _load_json(path: Path) -> List[Dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def seed_database(db: Session, dataset_dir: Path | None = None) -> Dict[str, int]:
    """Seed restaurants and dishes idempotently and verify referential integrity.

    Returns summary counts of inserted and total records.
    """
    data_dir = dataset_dir or (REPO_ROOT / "dataset")
    restaurants_data = _load_json(data_dir / "restaurants.json")
    dishes_data = _load_json(data_dir / "dishes.json")

    existing_restaurant_ids = set(db.scalars(select(Restaurant.id)).all())
    existing_dish_ids = set(db.scalars(select(Dish.id)).all())

    restaurants_inserted = 0
    restaurant_ids_in_seed = set()

    for row in restaurants_data:
        restaurant_ids_in_seed.add(row["id"])
        if row["id"] in existing_restaurant_ids:
            continue
        db.add(
            Restaurant(
                id=row["id"],
                name=row["name"],
                city=row["city"],
                cuisine=row["cuisine"],
                description=row["description"],
                lat=float(row["lat"]),
                lng=float(row["lng"]),
                rating=float(row["rating"]),
                open_hours=row["open_hours"],
                is_open=bool(row["is_open"]),
                price_band=int(row["price_band"]),
                image_url=get_restaurant_image_url(row["cuisine"]),
            )
        )
        restaurants_inserted += 1

    # Flush restaurants first so foreign keys on dishes are satisfied
    db.flush()

    dishes_inserted = 0
    for row in dishes_data:
        if row["restaurant_id"] not in restaurant_ids_in_seed:
            raise ValueError(
                f"Dish {row['id']} references unknown restaurant_id {row['restaurant_id']}"
            )
        if row["id"] in existing_dish_ids:
            continue
        db.add(
            Dish(
                id=row["id"],
                restaurant_id=row["restaurant_id"],
                name=row["name"],
                veg_type=row["veg_type"],
                jain_friendly=bool(row["jain_friendly"]),
                spice_level=int(row["spice_level"]),
                allergens=list(row.get("allergens") or []),
                price=float(row["price"]),
                prep_minutes=int(row["prep_minutes"]),
                rating=float(row["rating"]),
                image_url=get_dish_image_url(row["name"]),
            )
        )
        dishes_inserted += 1

    db.commit()

    total_restaurants = db.scalar(select(func.count()).select_from(Restaurant)) or 0
    total_dishes = db.scalar(select(func.count()).select_from(Dish)) or 0
    closed_restaurants = (
        db.scalar(
            select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
        )
        or 0
    )

    return {
        "restaurants_inserted": restaurants_inserted,
        "dishes_inserted": dishes_inserted,
        "total_restaurants": total_restaurants,
        "total_dishes": total_dishes,
        "closed_restaurants": closed_restaurants,
    }


def main() -> None:
    """Initialize tables and run idempotent dataset seeding."""
    init_db()
    with SessionLocal() as db:
        summary = seed_database(db)
    print(
        "Seeding complete: "
        f"{summary['restaurants_inserted']} restaurants inserted "
        f"(total={summary['total_restaurants']}, closed={summary['closed_restaurants']}), "
        f"{summary['dishes_inserted']} dishes inserted (total={summary['total_dishes']})."
    )


if __name__ == "__main__":
    main()
