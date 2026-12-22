import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app.models import Dish, Restaurant

DATASET_DIR = Path(__file__).resolve().parents[3] / "dataset" / "twiggy_genie_v1"
RESTAURANTS_PATH = DATASET_DIR / "restaurants.json"
DISHES_PATH = DATASET_DIR / "dishes.json"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def seed_restaurants(db: Session, rows: list[dict]) -> int:
    count = 0
    for row in rows:
        obj = db.get(Restaurant, row["id"])
        data = {
            "id": row["id"],
            "name": row["name"],
            "city": row["city"],
            "cuisine": row["cuisine"],
            "description": row.get("description"),
            "lat": float(row["lat"]),
            "lng": float(row["lng"]),
            "rating": float(row["rating"]),
            "open_hours": row.get("open_hours"),
            "is_open": bool(row["is_open"]),
            "price_band": int(row["price_band"]),
        }
        if obj is None:
            db.add(Restaurant(**data))
            count += 1
        else:
            for k, v in data.items():
                setattr(obj, k, v)
    return count


def seed_dishes(db: Session, rows: list[dict]) -> int:
    count = 0
    for row in rows:
        obj = db.get(Dish, row["id"])
        data = {
            "id": row["id"],
            "restaurant_id": row["restaurant_id"],
            "name": row["name"],
            "veg_type": row["veg_type"],
            "jain_friendly": bool(row["jain_friendly"]),
            "spice_level": int(row["spice_level"]),
            "allergens": row.get("allergens") or [],
            "price": float(row["price"]),
            "prep_minutes": int(row["prep_minutes"]),
            "rating": float(row["rating"]),
        }
        if obj is None:
            db.add(Dish(**data))
            count += 1
        else:
            for k, v in data.items():
                setattr(obj, k, v)
    return count


def seed(db: Session | None = None) -> dict:
    Base.metadata.create_all(bind=engine)
    restaurants = load_json(RESTAURANTS_PATH)
    dishes = load_json(DISHES_PATH)

    close = False
    if db is None:
        db = SessionLocal()
        close = True

    try:
        inserted_restaurants = seed_restaurants(db, restaurants)
        db.commit()  # commit restaurants first (dishes depend on them)

        inserted_dishes = seed_dishes(db, dishes)
        db.commit()

        total_restaurants = db.query(Restaurant).count()
        total_dishes = db.query(Dish).count()
        return {
            "dataset_restaurants": len(restaurants),
            "dataset_dishes": len(dishes),
            "inserted_restaurants": inserted_restaurants,
            "inserted_dishes": inserted_dishes,
            "total_restaurants": total_restaurants,
            "total_dishes": total_dishes,
        }
    finally:
        if close:
            db.close()


if __name__ == "__main__":
    result = seed()
    print(json.dumps(result, indent=2))
