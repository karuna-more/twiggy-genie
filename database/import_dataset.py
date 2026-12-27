import json
from pathlib import Path

from database.db import Base, engine, SessionLocal
from database.models import Restaurant, Dish, Intent

BASE_DIR = Path(__file__).resolve().parent.parent
DATASET_DIR = BASE_DIR / "dataset" / "twiggy_genie_v1"


def load_json(filename):
    path = DATASET_DIR / filename

    if not path.exists():
        raise FileNotFoundError(
            f"Dataset file not found: {path}"
        )

    with path.open("r", encoding="utf-8-sig") as file:
        return json.load(file)


def as_bool(value, default=False):
    if value is None or value == "":
        return default

    if isinstance(value, bool):
        return value

    return str(value).strip().lower() in ("true", "1", "yes", "y")


def as_float(value):
    if value is None or value == "":
        return None
    return float(value)


def as_int(value):
    if value is None or value == "":
        return None
    return int(value)


def as_text(value):
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def get_rows(data):
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in ("restaurants", "dishes", "intents", "data", "items"):
            if isinstance(data.get(key), list):
                return data[key]

    raise ValueError("Unexpected JSON dataset format")


def import_restaurants(session):
    rows = get_rows(load_json("restaurants.json"))

    for row in rows:
        restaurant = Restaurant(
            id=str(row["id"]),
            name=row["name"],
            city=row.get("city"),
            cuisine=row.get("cuisine"),
            description=row.get("description"),
            lat=as_float(row.get("lat")),
            lng=as_float(row.get("lng")),
            rating=as_float(row.get("rating")),
            open_hours=as_text(row.get("open_hours")),
            is_open=as_bool(row.get("is_open"), True),
            price_band=as_int(row.get("price_band")),
            raw_data=json.dumps(row, ensure_ascii=False),
        )
        session.merge(restaurant)

    print(f"Restaurants processed: {len(rows)}")


def import_dishes(session):
    rows = get_rows(load_json("dishes.json"))

    for row in rows:
        allergens = row.get("allergens", [])

        if isinstance(allergens, str):
            allergens = [
                item.strip()
                for item in allergens.split(";")
                if item.strip()
            ]

        dish = Dish(
            id=str(row["id"]),
            restaurant_id=str(row["restaurant_id"]),
            name=row["name"],
            veg_type=row.get("veg_type"),
            jain_friendly=as_bool(row.get("jain_friendly"), False),
            spice_level=as_int(row.get("spice_level")),
            allergens=as_text(allergens),
            price=as_float(row.get("price")),
            prep_minutes=as_int(row.get("prep_minutes")),
            rating=as_float(row.get("rating")),
            raw_data=json.dumps(row, ensure_ascii=False),
        )
        session.merge(dish)

    print(f"Dishes processed: {len(rows)}")


def import_intents(session):
    rows = get_rows(load_json("intents.json"))

    for row in rows:
        intent = Intent(
            text=row.get("text", ""),
            profile=as_text(row.get("profile")),
            expect=as_text(row.get("expect")),
        )
        session.add(intent)

    print(f"Intents processed: {len(rows)}")


def main():
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as session:
        try:
            import_restaurants(session)
            import_dishes(session)
            import_intents(session)
            session.commit()
            print("\nDataset imported successfully!")
        except Exception:
            session.rollback()
            raise


if __name__ == "__main__":
    main()
