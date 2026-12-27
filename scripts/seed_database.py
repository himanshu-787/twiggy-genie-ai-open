"""
Idempotent dataset ingestion script for Twiggy Genie.
Supports both JSON and CSV formats, normalizes fields, validates schema constraints,
handles missing metadata safely (without fabricating safety attributes), and writes
an import verification report.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.database import Base, SessionLocal, engine
from app.models.catalog import Dish, Restaurant


def _parse_bool(val: Any) -> Optional[bool]:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    return None


def _parse_allergens(val: Any) -> Tuple[Optional[List[str]], bool]:
    """Return (normalized_list_or_None, allergens_known)."""
    if val is None:
        return None, False
    if isinstance(val, list):
        cleaned = sorted({str(x).strip().lower() for x in val if str(x).strip()})
        return cleaned, True
    s = str(val).strip()
    if s == "":
        # In CSV, empty string represents empty list when column exists
        return [], True
    if s.lower() in ("unknown", "none", "null", "na"):
        return None, False
    sep = ";" if ";" in s else ","
    cleaned = sorted({part.strip().lower() for part in s.split(sep) if part.strip()})
    return cleaned, True


def _load_records(data_dir: Path, stem: str, prefer_format: str) -> List[Dict[str, Any]]:
    json_path = data_dir / f"{stem}.json"
    csv_path = data_dir / f"{stem}.csv"
    if prefer_format == "csv" and csv_path.exists():
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    if json_path.exists():
        with json_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, list):
                raise ValueError(f"{json_path} must contain a JSON array")
            return data
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    raise FileNotFoundError(f"Neither {json_path} nor {csv_path} found")


def seed_database(
    data_dir: Optional[Path] = None,
    prefer_format: str = "json",
    create_tables: bool = True,
) -> Dict[str, Any]:
    if data_dir is None:
        data_dir = REPO_ROOT / "data" / "raw"

    if create_tables:
        Base.metadata.create_all(bind=engine)

    raw_restaurants = _load_records(data_dir, "restaurants", prefer_format)
    raw_dishes = _load_records(data_dir, "dishes", prefer_format)

    report: Dict[str, Any] = {
        "source_dir": str(data_dir),
        "format": prefer_format,
        "restaurants_read": len(raw_restaurants),
        "dishes_read": len(raw_dishes),
        "restaurants_inserted": 0,
        "restaurants_updated": 0,
        "dishes_inserted": 0,
        "dishes_updated": 0,
        "skipped_invalid": [],
        "closed_restaurants": 0,
        "cities": [],
        "cuisines": [],
    }

    seen_restaurants = set()
    seen_dishes = set()

    with SessionLocal() as db:
        existing_restaurants = {r.id: r for r in db.query(Restaurant).all()}
        existing_dishes = {d.id: d for d in db.query(Dish).all()}

        new_restaurants = []
        for row in raw_restaurants:
            rid = str(row.get("id", "")).strip()
            if not rid or rid in seen_restaurants:
                report["skipped_invalid"].append({"type": "restaurant", "id": rid, "reason": "missing_or_duplicate"})
                continue
            seen_restaurants.add(rid)

            is_open = _parse_bool(row.get("is_open"))
            if is_open is None:
                is_open = False
            if not is_open:
                report["closed_restaurants"] += 1

            existing = existing_restaurants.get(rid)
            payload = dict(
                name=str(row["name"]).strip(),
                city=str(row["city"]).strip(),
                cuisine=str(row["cuisine"]).strip(),
                description=str(row.get("description") or "").strip(),
                lat=float(row["lat"]),
                lng=float(row["lng"]),
                rating=float(row["rating"]),
                open_hours=str(row.get("open_hours") or "10:00-23:00").strip(),
                is_open=is_open,
                price_band=int(row.get("price_band") or 2),
                raw_metadata=dict(row),
            )
            if existing is None:
                new_restaurants.append(Restaurant(id=rid, **payload))
                report["restaurants_inserted"] += 1
            else:
                for k, v in payload.items():
                    setattr(existing, k, v)
                report["restaurants_updated"] += 1

        if new_restaurants:
            db.add_all(new_restaurants)
        db.flush()

        new_dishes = []
        for row in raw_dishes:
            did = str(row.get("id", "")).strip()
            rid = str(row.get("restaurant_id", "")).strip()
            if not did or did in seen_dishes or rid not in seen_restaurants:
                report["skipped_invalid"].append({"type": "dish", "id": did, "reason": "missing_duplicate_or_orphan"})
                continue
            seen_dishes.add(did)

            veg_raw = row.get("veg_type")
            veg_type = str(veg_raw).strip().lower() if veg_raw not in (None, "") else None
            if veg_type not in ("veg", "egg", "nonveg", None):
                veg_type = None

            jain_friendly = _parse_bool(row.get("jain_friendly"))
            allergens, allergens_known = _parse_allergens(row.get("allergens"))

            existing = existing_dishes.get(did)
            payload = dict(
                restaurant_id=rid,
                name=str(row["name"]).strip(),
                veg_type=veg_type,
                jain_friendly=jain_friendly,
                spice_level=int(row.get("spice_level") if row.get("spice_level") not in (None, "") else 1),
                allergens=allergens,
                allergens_known=allergens_known,
                price=int(float(row["price"])),
                prep_minutes=int(float(row.get("prep_minutes") or 15)),
                rating=float(row.get("rating") or 4.0),
                is_available=True,
                raw_metadata=dict(row),
            )
            if existing is None:
                new_dishes.append(Dish(id=did, **payload))
                report["dishes_inserted"] += 1
            else:
                for k, v in payload.items():
                    setattr(existing, k, v)
                report["dishes_updated"] += 1

        if new_dishes:
            db.add_all(new_dishes)
        db.commit()

        report["cities"] = sorted({r[0] for r in db.query(Restaurant.city).distinct().all()})
        report["cuisines"] = sorted({r[0] for r in db.query(Restaurant.cuisine).distinct().all()})

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Twiggy Genie database from dataset")
    parser.add_argument("--data-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    parser.add_argument("--format", choices=["json", "csv"], default="json")
    parser.add_argument("--report-out", type=Path, default=REPO_ROOT / "data" / "import_report.json")
    args = parser.parse_args()

    report = seed_database(data_dir=args.data_dir, prefer_format=args.format)
    args.report_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
