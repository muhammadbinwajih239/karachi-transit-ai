"""Upgraded relational SQLite database layer with safe migrations, provenance, and data quality tools."""

from __future__ import annotations

import math
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

import pandas as pd

from src.config import (
    ALERTS_DEMO_CSV,
    BACKUPS_DIR,
    DATA_CATEGORIES,
    DB_PATH,
    REQUIRED_ROUTE_CSV_COLUMNS,
    VEHICLE_COLORS,
    VEHICLE_CSV_FILES,
    VEHICLE_DESCRIPTIONS,
    VEHICLE_LABELS,
    VEHICLE_TYPES,
)
from src.stop_matcher import (
    build_default_aliases_for_stop,
    canonical_stop_key,
    normalize_text,
)


def _now_iso() -> str:
    """Return current local timestamp as an ISO string (seconds precision)."""
    return datetime.now().replace(microsecond=0).isoformat()


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in meters between two GPS coordinates."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@contextmanager
def _connect(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with foreign keys, auto-commit, and guaranteed close."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _clean_text(value: object, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, float) and math.isnan(value):
        return default
    text = str(value).strip()
    return default if text.lower() == "nan" else text


def _clean_optional_float(value: object) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(num) or math.isinf(num) else num


def _clean_bool_int(value: object, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, float) and math.isnan(value):
        return default
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "y"):
        return 1
    if text in ("0", "false", "no", "n"):
        return 0
    return default


def _normalize_vehicle_type(raw: str) -> str:
    lookup = {v.lower(): v for v in VEHICLE_TYPES}
    lookup.update(
        {
            "mini bus": "Minibus",
            "mini-bus": "Minibus",
            "qingqi": "Chinchi",
            "chinchi rickshaw": "Chinchi",
            "ev-bus": "EV Bus",
            "ev bus": "EV Bus",
            "peoples bus": "People's Bus",
            "people's bus service": "People's Bus",
            "pink": "Pink Bus",
            "double decker bus": "Double Decker",
            "green line": "BRT",
            "orange line": "BRT",
        }
    )
    return lookup.get(raw.strip().lower(), raw.strip())


def _table_columns(conn: sqlite3.Connection, table_name: str) -> List[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return [str(r["name"]) for r in rows]


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Safely create new relational tables and add missing columns without losing data."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS data_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_key TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            publisher TEXT DEFAULT '',
            url TEXT DEFAULT '',
            doi TEXT DEFAULT '',
            license TEXT DEFAULT '',
            publication_date TEXT DEFAULT '',
            attribution_text TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            imported_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS vehicle_types (
            code TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            color_hex TEXT NOT NULL,
            description TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS stops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stop_key TEXT NOT NULL UNIQUE,
            canonical_name TEXT NOT NULL,
            area_name TEXT DEFAULT '',
            latitude REAL,
            longitude REAL,
            coordinate_accuracy TEXT NOT NULL DEFAULT 'unknown',
            source_id INTEGER,
            verification_status TEXT NOT NULL DEFAULT 'Unverified',
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(source_id) REFERENCES data_sources(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS stop_aliases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stop_id INTEGER NOT NULL,
            alias_text TEXT NOT NULL,
            alias_norm TEXT NOT NULL,
            language TEXT DEFAULT 'en',
            is_ambiguous INTEGER NOT NULL DEFAULT 0,
            source TEXT DEFAULT 'system',
            UNIQUE(stop_id, alias_norm),
            FOREIGN KEY(stop_id) REFERENCES stops(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS stop_transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_stop_id INTEGER NOT NULL,
            to_stop_id INTEGER NOT NULL,
            transfer_type TEXT NOT NULL DEFAULT 'walking',
            distance_meters REAL,
            walking_note TEXT DEFAULT '',
            verification_status TEXT NOT NULL DEFAULT 'Source-published',
            source_id INTEGER,
            UNIQUE(from_stop_id, to_stop_id, transfer_type),
            FOREIGN KEY(from_stop_id) REFERENCES stops(id) ON DELETE CASCADE,
            FOREIGN KEY(to_stop_id) REFERENCES stops(id) ON DELETE CASCADE,
            FOREIGN KEY(source_id) REFERENCES data_sources(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_code TEXT NOT NULL UNIQUE,
            route_name TEXT NOT NULL,
            vehicle_type TEXT NOT NULL,
            bidirectional INTEGER NOT NULL DEFAULT 1,
            fare_pkr REAL,
            fare_verified INTEGER NOT NULL DEFAULT 0,
            fare_note TEXT DEFAULT '',
            is_demo INTEGER NOT NULL DEFAULT 1,
            verification_status TEXT NOT NULL DEFAULT 'DEMO DATA, NOT VERIFIED',
            source_name TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS route_variants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id INTEGER NOT NULL,
            variant_code TEXT NOT NULL,
            direction TEXT NOT NULL DEFAULT 'Bidirectional',
            start_stop_id INTEGER,
            end_stop_id INTEGER,
            operating_status TEXT DEFAULT 'Unknown',
            UNIQUE(route_id, variant_code),
            FOREIGN KEY(route_id) REFERENCES routes(id) ON DELETE CASCADE,
            FOREIGN KEY(start_stop_id) REFERENCES stops(id) ON DELETE SET NULL,
            FOREIGN KEY(end_stop_id) REFERENCES stops(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS fares (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id INTEGER NOT NULL,
            fare_pkr REAL NOT NULL,
            fare_type TEXT NOT NULL DEFAULT 'standard',
            currency TEXT NOT NULL DEFAULT 'PKR',
            source_id INTEGER,
            source_url TEXT DEFAULT '',
            effective_date TEXT DEFAULT '',
            verification_status TEXT NOT NULL DEFAULT 'Unverified',
            notes TEXT DEFAULT '',
            FOREIGN KEY(route_id) REFERENCES routes(id) ON DELETE CASCADE,
            FOREIGN KEY(source_id) REFERENCES data_sources(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS verification_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            old_status TEXT DEFAULT '',
            new_status TEXT NOT NULL,
            changed_by TEXT DEFAULT 'system',
            evidence_note TEXT DEFAULT '',
            changed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            location TEXT NOT NULL,
            source TEXT NOT NULL,
            published_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'Medium',
            is_verified INTEGER NOT NULL DEFAULT 0,
            is_demo INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS passenger_favourites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            favourite_type TEXT NOT NULL,
            origin_name TEXT DEFAULT '',
            destination_name TEXT DEFAULT '',
            route_code TEXT DEFAULT '',
            label TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS recent_searches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            origin_name TEXT NOT NULL,
            destination_name TEXT NOT NULL,
            searched_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS passenger_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feedback_type TEXT NOT NULL,
            route_code TEXT DEFAULT '',
            stop_name TEXT DEFAULT '',
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Open',
            created_at TEXT NOT NULL
        );
        """
    )

    # Safely add new provenance columns to legacy `routes` table
    route_cols = set(_table_columns(conn, "routes"))
    additions = [
        ("route_number", "TEXT DEFAULT ''"),
        ("start_stop_id", "INTEGER"),
        ("end_stop_id", "INTEGER"),
        ("direction", "TEXT DEFAULT 'Bidirectional'"),
        ("operating_status", "TEXT DEFAULT 'Unknown'"),
        ("distance_km", "REAL"),
        ("source_id", "INTEGER"),
        ("source_url", "TEXT DEFAULT ''"),
        ("source_publication_date", "TEXT DEFAULT ''"),
        ("date_imported", "TEXT DEFAULT ''"),
        ("last_verified_date", "TEXT DEFAULT ''"),
        ("data_category", "TEXT DEFAULT 'Demo'"),
        ("variant_label", "TEXT DEFAULT ''"),
        ("notes", "TEXT DEFAULT ''"),
    ]
    for col_name, col_def in additions:
        if col_name not in route_cols:
            conn.execute(f"ALTER TABLE routes ADD COLUMN {col_name} {col_def}")

    feedback_cols = set(_table_columns(conn, "passenger_feedback"))
    feedback_additions = [
        ("route_code", "TEXT DEFAULT ''"),
        ("current_information", "TEXT DEFAULT ''"),
        ("suggested_correction", "TEXT DEFAULT ''"),
        ("evidence_url", "TEXT DEFAULT ''"),
        ("admin_note", "TEXT DEFAULT ''"),
        ("reviewed_at", "TEXT DEFAULT ''"),
    ]
    for col_name, col_def in feedback_additions:
        if col_name not in feedback_cols:
            conn.execute(f"ALTER TABLE passenger_feedback ADD COLUMN {col_name} {col_def}")

    # Recreate route_stops only if it lacks stop_id/variant_id OR still enforces NOT NULL on lat/lon
    rs_info = conn.execute("PRAGMA table_info(route_stops)").fetchall()
    if not rs_info:
        conn.execute(
            """
            CREATE TABLE route_stops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                route_id INTEGER NOT NULL,
                stop_order INTEGER NOT NULL,
                stop_name TEXT NOT NULL,
                area_name TEXT DEFAULT '',
                latitude REAL,
                longitude REAL,
                stop_id INTEGER,
                variant_id INTEGER,
                UNIQUE(route_id, stop_order),
                FOREIGN KEY(route_id) REFERENCES routes(id) ON DELETE CASCADE,
                FOREIGN KEY(stop_id) REFERENCES stops(id) ON DELETE SET NULL,
                FOREIGN KEY(variant_id) REFERENCES route_variants(id) ON DELETE SET NULL
            );
            """
        )
    else:
        col_map = {str(r["name"]): r for r in rs_info}
        lat_notnull = int(col_map["latitude"]["notnull"]) if "latitude" in col_map else 0
        needs_rebuild = "stop_id" not in col_map or "variant_id" not in col_map or lat_notnull == 1
        if needs_rebuild:
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.execute("ALTER TABLE route_stops RENAME TO route_stops_legacy;")
            conn.execute(
                """
                CREATE TABLE route_stops (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    route_id INTEGER NOT NULL,
                    stop_order INTEGER NOT NULL,
                    stop_name TEXT NOT NULL,
                    area_name TEXT DEFAULT '',
                    latitude REAL,
                    longitude REAL,
                    stop_id INTEGER,
                    variant_id INTEGER,
                    UNIQUE(route_id, stop_order),
                    FOREIGN KEY(route_id) REFERENCES routes(id) ON DELETE CASCADE,
                    FOREIGN KEY(stop_id) REFERENCES stops(id) ON DELETE SET NULL,
                    FOREIGN KEY(variant_id) REFERENCES route_variants(id) ON DELETE SET NULL
                );
                """
            )
            conn.execute(
                """
                INSERT INTO route_stops (id, route_id, stop_order, stop_name, area_name, latitude, longitude)
                SELECT id, route_id, stop_order, stop_name, area_name, latitude, longitude
                FROM route_stops_legacy;
                """
            )
            conn.execute("DROP TABLE route_stops_legacy;")
            conn.execute("PRAGMA foreign_keys = ON;")

    # Seed vehicle types lookup table idempotently
    for vt in VEHICLE_TYPES:
        conn.execute(
            """
            INSERT INTO vehicle_types (code, display_name, color_hex, description)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET
                display_name = excluded.display_name,
                color_hex = excluded.color_hex,
                description = excluded.description
            """,
            (vt, VEHICLE_LABELS.get(vt, vt), VEHICLE_COLORS.get(vt, "#0B4F6C"), VEHICLE_DESCRIPTIONS.get(vt, "")),
        )

    # Helpful indexes for fast route & stop lookups
    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_routes_vehicle_type ON routes(vehicle_type);
        CREATE INDEX IF NOT EXISTS idx_routes_category ON routes(data_category);
        CREATE INDEX IF NOT EXISTS idx_routes_source_id ON routes(source_id);
        CREATE INDEX IF NOT EXISTS idx_route_stops_route_order ON route_stops(route_id, stop_order);
        CREATE INDEX IF NOT EXISTS idx_route_stops_stop_id ON route_stops(stop_id);
        CREATE INDEX IF NOT EXISTS idx_route_stops_name ON route_stops(stop_name);
        CREATE INDEX IF NOT EXISTS idx_stops_canonical ON stops(canonical_name);
        CREATE INDEX IF NOT EXISTS idx_stop_aliases_norm ON stop_aliases(alias_norm);
        CREATE INDEX IF NOT EXISTS idx_stop_transfers_from ON stop_transfers(from_stop_id);
        CREATE INDEX IF NOT EXISTS idx_verification_history_entity ON verification_history(entity_type, entity_id);
        """
    )

    # Backfill data_category & stops links for any legacy rows migrated from MVP v1
    _backfill_legacy_records(conn)


def _backfill_legacy_records(conn: sqlite3.Connection) -> None:
    """Ensure legacy routes and route_stops link cleanly to stops and data_sources."""
    now = _now_iso()
    legacy_routes = conn.execute(
        "SELECT id, route_code, is_demo, data_category, date_imported, updated_at FROM routes"
    ).fetchall()
    if not legacy_routes:
        return

    demo_source_id = None
    has_demo = any(int(r["is_demo"]) == 1 for r in legacy_routes)
    if has_demo:
        demo_source_id = _ensure_data_source_conn(
            conn,
            source_key="demo_seed",
            name="Built-in Hackathon Demo Dataset",
            publisher="Karachi Transit AI (Illustrative Placeholder)",
            url="",
            doi="",
            license="Internal Demo Placeholder",
            publication_date="",
            attribution_text="Fictional corridors strictly labeled DEMO DATA, NOT VERIFIED.",
            notes="Kept for reference and testing; excluded by default when real datasets exist.",
        )

    for r in legacy_routes:
        if int(r["is_demo"]) == 1:
            conn.execute(
                """
                UPDATE routes
                SET data_category = 'Demo',
                    operating_status = COALESCE(NULLIF(operating_status, 'Unknown'), 'Demo Placeholder'),
                    source_id = COALESCE(source_id, ?),
                    date_imported = COALESCE(NULLIF(date_imported, ''), ?)
                WHERE id = ?
                """,
                (demo_source_id, r["updated_at"] or now, r["id"]),
            )

    # Backfill stops table for any route_stops rows lacking stop_id
    unlinked = conn.execute(
        "SELECT id, route_id, stop_name, area_name, latitude, longitude FROM route_stops WHERE stop_id IS NULL"
    ).fetchall()
    for rs in unlinked:
        route_row = conn.execute("SELECT is_demo, source_id FROM routes WHERE id = ?", (rs["route_id"],)).fetchone()
        is_demo_r = int(route_row["is_demo"]) == 1 if route_row else True
        s_key = canonical_stop_key(rs["stop_name"])
        if is_demo_r:
            s_key = f"demo_{s_key}"
        sid = _upsert_stop_conn(
            conn,
            stop_key=s_key,
            canonical_name=str(rs["stop_name"]).strip(),
            area_name=str(rs["area_name"] or "").strip(),
            latitude=rs["latitude"],
            longitude=rs["longitude"],
            coordinate_accuracy="demo_approx" if is_demo_r else "unknown",
            source_id=route_row["source_id"] if route_row else demo_source_id,
            verification_status="Demo" if is_demo_r else "Unverified",
            register_aliases=not is_demo_r,
        )
        conn.execute("UPDATE route_stops SET stop_id = ? WHERE id = ?", (sid, rs["id"]))


def _ensure_data_source_conn(
    conn: sqlite3.Connection,
    source_key: str,
    name: str,
    publisher: str = "",
    url: str = "",
    doi: str = "",
    license: str = "",
    publication_date: str = "",
    attribution_text: str = "",
    notes: str = "",
) -> int:
    now = _now_iso()
    conn.execute(
        """
        INSERT INTO data_sources (
            source_key, name, publisher, url, doi, license,
            publication_date, attribution_text, notes, imported_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(source_key) DO UPDATE SET
            name = excluded.name,
            publisher = excluded.publisher,
            url = excluded.url,
            doi = excluded.doi,
            license = excluded.license,
            publication_date = excluded.publication_date,
            attribution_text = excluded.attribution_text,
            notes = excluded.notes
        """,
        (source_key, name, publisher, url, doi, license, publication_date, attribution_text, notes, now),
    )
    row = conn.execute("SELECT id FROM data_sources WHERE source_key = ?", (source_key,)).fetchone()
    return int(row["id"])


def ensure_data_source(
    source_key: str,
    name: str,
    publisher: str = "",
    url: str = "",
    doi: str = "",
    license: str = "",
    publication_date: str = "",
    attribution_text: str = "",
    notes: str = "",
    db_path: Path = DB_PATH,
) -> int:
    with _connect(db_path) as conn:
        return _ensure_data_source_conn(
            conn, source_key, name, publisher, url, doi, license, publication_date, attribution_text, notes
        )


def _upsert_stop_conn(
    conn: sqlite3.Connection,
    stop_key: str,
    canonical_name: str,
    area_name: str = "",
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    coordinate_accuracy: str = "missing",
    source_id: Optional[int] = None,
    verification_status: str = "Unverified",
    notes: str = "",
    register_aliases: bool = True,
) -> int:
    now = _now_iso()
    existing = conn.execute(
        "SELECT id, latitude, longitude, coordinate_accuracy, verification_status, area_name FROM stops WHERE stop_key = ?",
        (stop_key,),
    ).fetchone()
    has_coords = latitude is not None and longitude is not None
    if existing:
        sid = int(existing["id"])
        # Never wipe existing real coordinates with NULL
        new_lat = latitude if has_coords else existing["latitude"]
        new_lon = longitude if has_coords else existing["longitude"]
        new_acc = coordinate_accuracy if has_coords else existing["coordinate_accuracy"]
        new_area = area_name if area_name else (existing["area_name"] or "")
        conn.execute(
            """
            UPDATE stops
            SET canonical_name = ?, area_name = ?, latitude = ?, longitude = ?,
                coordinate_accuracy = ?, updated_at = ?
            WHERE id = ?
            """,
            (canonical_name, new_area, new_lat, new_lon, new_acc, now, sid),
        )
    else:
        cur = conn.execute(
            """
            INSERT INTO stops (
                stop_key, canonical_name, area_name, latitude, longitude,
                coordinate_accuracy, source_id, verification_status, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stop_key,
                canonical_name,
                area_name,
                latitude if has_coords else None,
                longitude if has_coords else None,
                coordinate_accuracy if has_coords else "missing",
                source_id,
                verification_status,
                notes,
                now,
                now,
            ),
        )
        sid = int(cur.lastrowid)

    if register_aliases:
        # Always index canonical normalized variant + curated spellings
        conn.execute(
            """
            INSERT OR IGNORE INTO stop_aliases (stop_id, alias_text, alias_norm, language, is_ambiguous, source)
            VALUES (?, ?, ?, 'en', 0, 'canonical')
            """,
            (sid, canonical_name, normalize_text(canonical_name)),
        )
        for alias_text, lang, is_amb in build_default_aliases_for_stop(canonical_name):
            norm = normalize_text(alias_text)
            if norm:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO stop_aliases (stop_id, alias_text, alias_norm, language, is_ambiguous, source)
                    VALUES (?, ?, ?, ?, ?, 'system')
                    """,
                    (sid, alias_text, norm, lang, is_amb),
                )
    return sid


def init_db(db_path: Path = DB_PATH, seed_demo: bool = True) -> None:
    """Create/safely migrate all SQLite tables and seed demo CSVs only on an empty DB."""
    with _connect(db_path) as conn:
        _migrate_schema(conn)

    if seed_demo:
        with _connect(db_path) as conn:
            route_count = int(conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0])
            alert_count = int(conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0])

        if route_count == 0:
            for vehicle_type, csv_path in VEHICLE_CSV_FILES.items():
                if csv_path.exists():
                    df = pd.read_csv(csv_path)
                    import_routes_dataframe(
                        df,
                        default_vehicle_type=vehicle_type,
                        db_path=db_path,
                        replace_existing=True,
                    )

        if alert_count == 0 and ALERTS_DEMO_CSV.exists():
            seed_alerts_from_csv(ALERTS_DEMO_CSV, db_path=db_path)


def validate_routes_dataframe(
    df: pd.DataFrame,
    default_vehicle_type: Optional[str] = None,
) -> Tuple[bool, List[str], pd.DataFrame]:
    """Validate uploaded route CSV data and return normalized rows + errors."""
    errors: List[str] = []
    if df is None or df.empty:
        return False, ["The CSV file is empty. Please add at least one route row."], pd.DataFrame()

    normalized = df.copy()
    normalized.columns = [str(c).strip().lower() for c in normalized.columns]

    minimal_required = ["route_code", "route_name", "stop_order", "stop_name"]
    if default_vehicle_type is None:
        minimal_required.append("vehicle_type")

    missing = [col for col in minimal_required if col not in normalized.columns]
    if missing:
        errors.append(f"Missing required column(s): {', '.join(missing)}")
        return False, errors, pd.DataFrame()

    cleaned_rows: List[Dict[str, object]] = []
    for idx, row in normalized.iterrows():
        line_no = idx + 2
        route_code = _clean_text(row.get("route_code")).upper()
        route_name = _clean_text(row.get("route_name"))
        vehicle_raw = _clean_text(row.get("vehicle_type"), default_vehicle_type or "")
        vehicle_type = _normalize_vehicle_type(vehicle_raw)
        stop_name = _clean_text(row.get("stop_name"))
        area_name = _clean_text(row.get("area_name"), stop_name)

        if not route_code:
            errors.append(f"Row {line_no}: 'route_code' cannot be empty.")
        if not route_name:
            errors.append(f"Row {line_no}: 'route_name' cannot be empty.")
        if vehicle_type not in VEHICLE_TYPES:
            errors.append(
                f"Row {line_no}: 'vehicle_type' must be one of {', '.join(VEHICLE_TYPES)} (got '{vehicle_raw}')."
            )
        if not stop_name:
            errors.append(f"Row {line_no}: 'stop_name' cannot be empty.")

        stop_order_num = _clean_optional_float(row.get("stop_order"))
        if stop_order_num is None or stop_order_num < 1 or int(stop_order_num) != stop_order_num:
            errors.append(f"Row {line_no}: 'stop_order' must be a positive whole number.")
            stop_order = 0
        else:
            stop_order = int(stop_order_num)

        lat = _clean_optional_float(row.get("latitude"))
        lon = _clean_optional_float(row.get("longitude"))
        # Allow both blank (missing) coords for non-geocoded official stops,
        # OR validate strictly when provided.
        if (lat is None) != (lon is None):
            errors.append(f"Row {line_no}: provide both latitude and longitude, or leave both blank.")
        if lat is not None and not (-90.0 <= lat <= 90.0):
            errors.append(f"Row {line_no}: 'latitude' must be a valid number between -90 and 90.")
        if lon is not None and not (-180.0 <= lon <= 180.0):
            errors.append(f"Row {line_no}: 'longitude' must be a valid number between -180 and 180.")

        fare_pkr = _clean_optional_float(row.get("fare_pkr"))
        if fare_pkr is not None and fare_pkr < 0:
            errors.append(f"Row {line_no}: 'fare_pkr' cannot be negative.")

        is_demo = _clean_bool_int(row.get("is_demo"), default=1)
        fare_verified = _clean_bool_int(row.get("fare_verified"), default=0)
        if fare_pkr is None or fare_pkr <= 0 or is_demo == 1:
            fare_verified = 0

        data_category = _clean_text(row.get("data_category"))
        if data_category not in DATA_CATEGORIES:
            data_category = "Demo" if is_demo else "Unverified"

        verification_status = _clean_text(row.get("verification_status"))
        if not verification_status:
            verification_status = "DEMO DATA, NOT VERIFIED" if is_demo else data_category

        cleaned_rows.append(
            {
                "route_code": route_code,
                "route_name": route_name,
                "vehicle_type": vehicle_type,
                "stop_order": stop_order,
                "stop_name": stop_name,
                "area_name": area_name,
                "latitude": lat,
                "longitude": lon,
                "bidirectional": _clean_bool_int(row.get("bidirectional"), default=1),
                "fare_pkr": fare_pkr,
                "fare_verified": fare_verified,
                "fare_note": _clean_text(row.get("fare_note")),
                "is_demo": is_demo,
                "data_category": data_category,
                "operating_status": _clean_text(row.get("operating_status"), "Demo Placeholder" if is_demo else "Unknown"),
                "verification_status": verification_status,
                "source_name": _clean_text(row.get("source_name")),
                "source_url": _clean_text(row.get("source_url")),
            }
        )

    if errors:
        return False, errors[:25], pd.DataFrame()

    clean_df = pd.DataFrame(cleaned_rows)
    dups = clean_df.duplicated(subset=["route_code", "stop_order"], keep=False)
    if dups.any():
        bad = clean_df.loc[dups, ["route_code", "stop_order"]].drop_duplicates()
        for _, r in bad.iterrows():
            errors.append(f"Duplicate stop_order {r['stop_order']} found in route '{r['route_code']}'.")
        return False, errors, pd.DataFrame()

    return True, [], clean_df


def import_routes_dataframe(
    df: pd.DataFrame,
    default_vehicle_type: Optional[str] = None,
    override_is_demo: Optional[bool] = None,
    override_source: Optional[str] = None,
    override_verification_status: Optional[str] = None,
    override_data_category: Optional[str] = None,
    replace_existing: bool = True,
    db_path: Path = DB_PATH,
) -> Tuple[bool, str, int]:
    """Validate and idempotently import routes + canonical stops into SQLite."""
    ok, errors, clean_df = validate_routes_dataframe(df, default_vehicle_type=default_vehicle_type)
    if not ok:
        return False, " | ".join(errors), 0

    if override_is_demo is not None:
        clean_df["is_demo"] = 1 if override_is_demo else 0
        if override_is_demo:
            clean_df["fare_verified"] = 0
            clean_df["data_category"] = "Demo"
            clean_df["verification_status"] = override_verification_status or "DEMO DATA, NOT VERIFIED"
        else:
            cat = override_data_category if override_data_category in DATA_CATEGORIES else "Unverified"
            clean_df["data_category"] = cat
            clean_df["verification_status"] = override_verification_status or cat
    elif override_data_category in DATA_CATEGORIES:
        clean_df["data_category"] = override_data_category

    if override_source is not None and override_source.strip():
        clean_df["source_name"] = override_source.strip()

    now = _now_iso()
    routes_saved = 0

    with _connect(db_path) as conn:
        _migrate_schema(conn)
        for route_code, group in clean_df.groupby("route_code", sort=True):
            group = group.sort_values("stop_order")
            first = group.iloc[0]
            is_demo_val = int(first["is_demo"])

            source_name = str(first["source_name"] or ("Built-in Demo" if is_demo_val else "Admin CSV Upload"))
            source_key = "demo_seed" if is_demo_val else f"csv_{canonical_stop_key(source_name)[:40]}"
            src_id = _ensure_data_source_conn(
                conn,
                source_key=source_key,
                name=source_name,
                url=str(first["source_url"] or ""),
                license="Internal Demo" if is_demo_val else "User-supplied CSV",
            )

            existing = conn.execute(
                "SELECT id, verification_status FROM routes WHERE route_code = ?", (route_code,)
            ).fetchone()
            if existing and not replace_existing:
                continue

            if existing:
                route_id = int(existing["id"])
                conn.execute(
                    """
                    UPDATE routes
                    SET route_name = ?, vehicle_type = ?, bidirectional = ?,
                        fare_pkr = ?, fare_verified = ?, fare_note = ?,
                        is_demo = ?, data_category = ?, operating_status = ?,
                        verification_status = ?, source_name = ?, source_url = ?,
                        source_id = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        first["route_name"],
                        first["vehicle_type"],
                        int(first["bidirectional"]),
                        None if pd.isna(first["fare_pkr"]) else float(first["fare_pkr"]),
                        int(first["fare_verified"]),
                        first["fare_note"],
                        is_demo_val,
                        first["data_category"],
                        first["operating_status"],
                        first["verification_status"],
                        source_name,
                        first["source_url"],
                        src_id,
                        now,
                        route_id,
                    ),
                )
                conn.execute("DELETE FROM route_stops WHERE route_id = ?", (route_id,))
            else:
                cur = conn.execute(
                    """
                    INSERT INTO routes (
                        route_code, route_number, route_name, vehicle_type, bidirectional,
                        fare_pkr, fare_verified, fare_note, is_demo, data_category,
                        operating_status, verification_status, source_name, source_url,
                        source_id, date_imported, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        route_code,
                        route_code,
                        first["route_name"],
                        first["vehicle_type"],
                        int(first["bidirectional"]),
                        None if pd.isna(first["fare_pkr"]) else float(first["fare_pkr"]),
                        int(first["fare_verified"]),
                        first["fare_note"],
                        is_demo_val,
                        first["data_category"],
                        first["operating_status"],
                        first["verification_status"],
                        source_name,
                        first["source_url"],
                        src_id,
                        now,
                        now,
                    ),
                )
                route_id = int(cur.lastrowid)

            # Upsert canonical stops and link ordered route_stops
            stop_ids_in_order: List[int] = []
            for _, srow in group.iterrows():
                lat_val = None if pd.isna(srow["latitude"]) else float(srow["latitude"])
                lon_val = None if pd.isna(srow["longitude"]) else float(srow["longitude"])
                s_key = canonical_stop_key(srow["stop_name"])
                if is_demo_val:
                    s_key = f"demo_{s_key}"
                coord_acc = (
                    "demo_approx" if (is_demo_val and lat_val is not None)
                    else ("admin_entered" if lat_val is not None else "missing")
                )
                sid = _upsert_stop_conn(
                    conn,
                    stop_key=s_key,
                    canonical_name=str(srow["stop_name"]).strip(),
                    area_name=str(srow["area_name"] or "").strip(),
                    latitude=lat_val,
                    longitude=lon_val,
                    coordinate_accuracy=coord_acc,
                    source_id=src_id,
                    verification_status=str(first["data_category"]),
                    register_aliases=not is_demo_val,
                )
                stop_ids_in_order.append(sid)

            start_sid = stop_ids_in_order[0] if stop_ids_in_order else None
            end_sid = stop_ids_in_order[-1] if stop_ids_in_order else None
            direction_str = "Bidirectional" if int(first["bidirectional"]) == 1 else "One-way"

            conn.execute(
                "UPDATE routes SET start_stop_id = ?, end_stop_id = ?, direction = ? WHERE id = ?",
                (start_sid, end_sid, direction_str, route_id),
            )
            conn.execute(
                """
                INSERT INTO route_variants (route_id, variant_code, direction, start_stop_id, end_stop_id, operating_status)
                VALUES (?, 'main', ?, ?, ?, ?)
                ON CONFLICT(route_id, variant_code) DO UPDATE SET
                    direction = excluded.direction,
                    start_stop_id = excluded.start_stop_id,
                    end_stop_id = excluded.end_stop_id,
                    operating_status = excluded.operating_status
                """,
                (route_id, direction_str, start_sid, end_sid, first["operating_status"]),
            )
            variant_id = int(
                conn.execute(
                    "SELECT id FROM route_variants WHERE route_id = ? AND variant_code = 'main'", (route_id,)
                ).fetchone()["id"]
            )

            for (_, srow), sid in zip(group.iterrows(), stop_ids_in_order):
                lat_val = None if pd.isna(srow["latitude"]) else float(srow["latitude"])
                lon_val = None if pd.isna(srow["longitude"]) else float(srow["longitude"])
                conn.execute(
                    """
                    INSERT INTO route_stops (
                        route_id, stop_order, stop_name, area_name, latitude, longitude, stop_id, variant_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        route_id,
                        int(srow["stop_order"]),
                        srow["stop_name"],
                        srow["area_name"],
                        lat_val,
                        lon_val,
                        sid,
                        variant_id,
                    ),
                )

            if not pd.isna(first["fare_pkr"]) and float(first["fare_pkr"]) > 0 and int(first["fare_verified"]) == 1 and not is_demo_val:
                conn.execute("DELETE FROM fares WHERE route_id = ? AND fare_type = 'standard'", (route_id,))
                conn.execute(
                    """
                    INSERT INTO fares (route_id, fare_pkr, fare_type, currency, source_id, source_url, effective_date, verification_status, notes)
                    VALUES (?, ?, 'standard', 'PKR', ?, ?, ?, 'Independently verified', ?)
                    """,
                    (route_id, float(first["fare_pkr"]), src_id, first["source_url"], now[:10], first["fare_note"]),
                )

            conn.execute(
                """
                INSERT INTO verification_history (entity_type, entity_id, old_status, new_status, changed_by, evidence_note, changed_at)
                VALUES ('route', ?, ?, ?, 'importer', ?, ?)
                """,
                (
                    route_code,
                    existing["verification_status"] if existing else "",
                    str(first["verification_status"]),
                    f"CSV import ({source_name})",
                    now,
                ),
            )
            routes_saved += 1

    return True, f"Successfully imported/updated {routes_saved} route(s).", routes_saved


def has_real_routes(db_path: Path = DB_PATH) -> bool:
    """Return True if at least one non-demo route exists in the database."""
    with _connect(db_path) as conn:
        cnt = int(conn.execute("SELECT COUNT(*) FROM routes WHERE is_demo = 0").fetchone()[0])
    return cnt > 0


def load_routes_flat_df(
    vehicle_type: Optional[str] = None,
    include_demo: bool = True,
    db_path: Path = DB_PATH,
) -> pd.DataFrame:
    """Load routes joined with ordered stops and provenance fields."""
    clauses: List[str] = []
    params: List[object] = []
    if vehicle_type and vehicle_type in VEHICLE_TYPES:
        clauses.append("r.vehicle_type = ?")
        params.append(vehicle_type)
    if not include_demo:
        clauses.append("r.is_demo = 0")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"""
        SELECT
            r.id AS route_id,
            r.route_code,
            r.route_number,
            r.route_name,
            r.vehicle_type,
            s.stop_order,
            s.stop_id,
            COALESCE(st.canonical_name, s.stop_name) AS stop_name,
            COALESCE(NULLIF(st.area_name, ''), s.area_name) AS area_name,
            COALESCE(st.latitude, s.latitude) AS latitude,
            COALESCE(st.longitude, s.longitude) AS longitude,
            COALESCE(st.coordinate_accuracy, 'unknown') AS coordinate_accuracy,
            r.bidirectional,
            r.direction,
            r.operating_status,
            r.distance_km,
            r.fare_pkr,
            r.fare_verified,
            r.fare_note,
            r.is_demo,
            r.data_category,
            r.verification_status,
            r.source_name,
            r.source_url,
            r.source_publication_date,
            r.date_imported,
            r.last_verified_date,
            r.updated_at
        FROM routes r
        LEFT JOIN route_stops s ON s.route_id = r.id
        LEFT JOIN stops st ON st.id = s.stop_id
        {where_sql}
        ORDER BY r.vehicle_type, r.route_code, s.stop_order
    """
    with _connect(db_path) as conn:
        return pd.read_sql_query(query, conn, params=tuple(params))


def load_routes_summary_df(
    vehicle_type: Optional[str] = None,
    include_demo: bool = True,
    db_path: Path = DB_PATH,
) -> pd.DataFrame:
    """Load one summary row per route including start/end stops, provenance, and stop counts."""
    clauses: List[str] = []
    params: List[object] = []
    if vehicle_type and vehicle_type in VEHICLE_TYPES:
        clauses.append("r.vehicle_type = ?")
        params.append(vehicle_type)
    if not include_demo:
        clauses.append("r.is_demo = 0")
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    query = f"""
        SELECT
            r.id AS route_id,
            r.route_code,
            r.route_number,
            r.route_name,
            r.vehicle_type,
            COUNT(s.id) AS stop_count,
            SUM(CASE WHEN COALESCE(st.latitude, s.latitude) IS NOT NULL THEN 1 ELSE 0 END) AS geocoded_stop_count,
            s_start.canonical_name AS start_stop,
            s_end.canonical_name AS end_stop,
            r.bidirectional,
            r.direction,
            r.operating_status,
            r.distance_km,
            r.fare_pkr,
            r.fare_verified,
            r.fare_note,
            r.is_demo,
            r.data_category,
            r.verification_status,
            r.source_name,
            r.source_url,
            r.source_publication_date,
            r.date_imported,
            r.last_verified_date,
            r.updated_at
        FROM routes r
        LEFT JOIN route_stops s ON s.route_id = r.id
        LEFT JOIN stops st ON st.id = s.stop_id
        LEFT JOIN stops s_start ON s_start.id = r.start_stop_id
        LEFT JOIN stops s_end ON s_end.id = r.end_stop_id
        {where_sql}
        GROUP BY r.id
        ORDER BY r.is_demo ASC, r.vehicle_type, r.route_code
    """
    with _connect(db_path) as conn:
        return pd.read_sql_query(query, conn, params=tuple(params))


def get_all_stops(db_path: Path = DB_PATH, include_demo: bool = True) -> List[str]:
    """Return sorted unique stop names (excludes demo-only stops when include_demo=False)."""
    with _connect(db_path) as conn:
        if include_demo:
            rows = conn.execute(
                "SELECT DISTINCT canonical_name FROM stops ORDER BY canonical_name COLLATE NOCASE"
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT DISTINCT st.canonical_name
                FROM stops st
                INNER JOIN route_stops rs ON rs.stop_id = st.id
                INNER JOIN routes r ON r.id = rs.route_id
                WHERE r.is_demo = 0
                ORDER BY st.canonical_name COLLATE NOCASE
                """
            ).fetchall()
    return [str(r["canonical_name"]) for r in rows]


def get_stops_catalog(db_path: Path = DB_PATH, include_demo: bool = False) -> List[Dict[str, object]]:
    """Return full stop records for stop matching and admin editing."""
    with _connect(db_path) as conn:
        if include_demo:
            rows = conn.execute(
                "SELECT id, stop_key, canonical_name, area_name, latitude, longitude, coordinate_accuracy, verification_status, notes FROM stops ORDER BY canonical_name COLLATE NOCASE"
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT DISTINCT st.id, st.stop_key, st.canonical_name, st.area_name,
                       st.latitude, st.longitude, st.coordinate_accuracy, st.verification_status, st.notes
                FROM stops st
                INNER JOIN route_stops rs ON rs.stop_id = st.id
                INNER JOIN routes r ON r.id = rs.route_id
                WHERE r.is_demo = 0
                ORDER BY st.canonical_name COLLATE NOCASE
                """
            ).fetchall()
    return [dict(r) for r in rows]


def get_stop_aliases_map(db_path: Path = DB_PATH) -> Dict[str, List[int]]:
    """Return {normalized_alias: [stop_id, ...]} from SQLite."""
    mapping: Dict[str, List[int]] = {}
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT stop_id, alias_norm FROM stop_aliases").fetchall()
    for row in rows:
        key = str(row["alias_norm"])
        mapping.setdefault(key, []).append(int(row["stop_id"]))
    return mapping


def get_stop_aliases_df(db_path: Path = DB_PATH) -> pd.DataFrame:
    with _connect(db_path) as conn:
        return pd.read_sql_query(
            """
            SELECT a.id, st.canonical_name, a.alias_text, a.alias_norm, a.language, a.is_ambiguous, a.source
            FROM stop_aliases a
            INNER JOIN stops st ON st.id = a.stop_id
            ORDER BY st.canonical_name, a.alias_text
            """,
            conn,
        )


def get_route_detail(route_code: str, db_path: Path = DB_PATH) -> Optional[Dict[str, object]]:
    """Return one non-demo route and its ordered stops without exposing demo routes."""
    clean_code = str(route_code or "").strip()
    if not clean_code:
        return None
    with _connect(db_path) as conn:
        route = conn.execute(
            """
            SELECT r.*, ds.name AS source_name_full, ds.url AS source_url_full,
                   ds.license AS source_license, ds.publication_date AS source_publication_date_full
            FROM routes r
            LEFT JOIN data_sources ds ON ds.id = r.source_id
            WHERE r.route_code = ? AND r.is_demo = 0
            """,
            (clean_code,),
        ).fetchone()
        if route is None:
            return None
        stops = conn.execute(
            """
            SELECT rs.stop_order, COALESCE(st.canonical_name, rs.stop_name) AS stop_name,
                   COALESCE(NULLIF(st.area_name, ''), rs.area_name) AS area_name,
                   COALESCE(st.latitude, rs.latitude) AS latitude,
                   COALESCE(st.longitude, rs.longitude) AS longitude,
                   COALESCE(st.coordinate_accuracy, 'unknown') AS coordinate_accuracy,
                   st.verification_status
            FROM route_stops rs
            LEFT JOIN stops st ON st.id = rs.stop_id
            WHERE rs.route_id = ?
            ORDER BY rs.stop_order
            """,
            (int(route["id"]),),
        ).fetchall()
    detail = dict(route)
    detail["stops"] = [dict(row) for row in stops]
    return detail


def get_public_routes_directory(
    query: str = "",
    vehicle_type: str = "",
    db_path: Path = DB_PATH,
) -> List[Dict[str, object]]:
    """Search and filter only real passenger route records."""
    summary = load_routes_summary_df(include_demo=False, db_path=db_path)
    if summary.empty:
        return []
    if vehicle_type and vehicle_type != "All routes":
        summary = summary[
            summary["vehicle_type"].fillna("").astype(str).str.casefold()
            == vehicle_type.casefold()
        ]
    clean_query = str(query or "").strip().casefold()
    if clean_query:
        flat = load_routes_flat_df(include_demo=False, db_path=db_path)
        route_stop_hits = set()
        if not flat.empty:
            stop_mask = (
                flat["stop_name"].fillna("").astype(str).str.casefold().str.contains(clean_query, regex=False)
                | flat["area_name"].fillna("").astype(str).str.casefold().str.contains(clean_query, regex=False)
            )
            route_stop_hits = set(flat.loc[stop_mask, "route_code"].astype(str).tolist())
        searchable = pd.concat(
            [
                summary["route_code"].fillna("").astype(str),
                summary["route_name"].fillna("").astype(str),
                summary["vehicle_type"].fillna("").astype(str),
                summary["start_stop"].fillna("").astype(str),
                summary["end_stop"].fillna("").astype(str),
            ],
            axis=1,
        ).apply(lambda row: " | ".join(row.values).casefold(), axis=1)
        summary = summary[
            searchable.str.contains(clean_query, regex=False)
            | summary["route_code"].isin(route_stop_hits)
        ]
    return summary.to_dict(orient="records")


def get_public_areas_directory(query: str = "", db_path: Path = DB_PATH) -> List[Dict[str, object]]:
    """Build a searchable area/stop directory from stops used by real routes."""
    catalog = get_stops_catalog(db_path=db_path, include_demo=False)
    aliases = get_stop_aliases_map(db_path=db_path)
    clean_query = str(query or "").strip().casefold()
    items: Dict[str, Dict[str, object]] = {}
    with _connect(db_path) as conn:
        for stop in catalog:
            area = str(stop.get("area_name") or "").strip()
            name = str(stop.get("canonical_name") or "").strip()
            area_label = area or name
            key = area_label.casefold()
            if clean_query:
                alias_text = ""
                stop_aliases = conn.execute(
                    "SELECT alias_text FROM stop_aliases WHERE stop_id = ?", (int(stop["id"]),)
                ).fetchall()
                alias_text = " ".join(str(row["alias_text"]) for row in stop_aliases)
                haystack = f"{area_label} {name} {alias_text}".casefold()
                if clean_query not in haystack:
                    continue
            entry = items.setdefault(
                key,
                {"area_name": area_label, "stops": [], "route_codes": set(), "vehicle_types": set(), "has_coordinates": False},
            )
            entry["stops"].append(name)
            if stop.get("latitude") is not None and stop.get("longitude") is not None:
                entry["has_coordinates"] = True
            rows = conn.execute(
                """
                SELECT DISTINCT r.route_code, r.vehicle_type
                FROM route_stops rs
                INNER JOIN routes r ON r.id = rs.route_id
                WHERE rs.stop_id = ? AND r.is_demo = 0
                """,
                (int(stop["id"]),),
            ).fetchall()
            for row in rows:
                entry["route_codes"].add(str(row["route_code"]))
                entry["vehicle_types"].add(str(row["vehicle_type"]))
    result = []
    for entry in items.values():
        entry["stops"] = sorted(set(entry["stops"]), key=str.casefold)
        entry["route_codes"] = sorted(entry["route_codes"])
        entry["vehicle_types"] = sorted(entry["vehicle_types"])
        result.append(entry)
    return sorted(result, key=lambda row: str(row["area_name"]).casefold())


def get_area_routes(area_name: str, db_path: Path = DB_PATH) -> List[Dict[str, object]]:
    """Return real route summaries whose stops belong to an area name or canonical stop."""
    clean = str(area_name or "").strip().casefold()
    if not clean:
        return []
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT r.route_code
            FROM routes r
            INNER JOIN route_stops rs ON rs.route_id = r.id
            LEFT JOIN stops st ON st.id = rs.stop_id
            WHERE r.is_demo = 0
              AND (
                  LOWER(COALESCE(st.area_name, '')) = ?
                  OR LOWER(COALESCE(st.canonical_name, rs.stop_name)) = ?
                  OR LOWER(COALESCE(rs.area_name, '')) = ?
              )
            """,
            (clean, clean, clean),
        ).fetchall()
    codes = {str(row["route_code"]) for row in rows}
    summary = load_routes_summary_df(include_demo=False, db_path=db_path)
    if summary.empty:
        return []
    return summary[summary["route_code"].isin(codes)].to_dict(orient="records")


def get_public_fare_summary(db_path: Path = DB_PATH) -> pd.DataFrame:
    """Return category-level fares only for verified, non-demo routes."""
    summary = load_routes_summary_df(include_demo=False, db_path=db_path)
    if summary.empty:
        return pd.DataFrame()
    verified = summary[
        (summary["fare_verified"].fillna(0).astype(int) == 1)
        & summary["fare_pkr"].notna()
    ].copy()
    if verified.empty:
        return pd.DataFrame(
            columns=["vehicle_type", "verified_route_count", "minimum_fare_pkr", "maximum_fare_pkr"]
        )
    return (
        verified.groupby("vehicle_type", dropna=False)["fare_pkr"]
        .agg(["count", "min", "max"])
        .reset_index()
        .rename(
            columns={
                "vehicle_type": "vehicle_type",
                "count": "verified_route_count",
                "min": "minimum_fare_pkr",
                "max": "maximum_fare_pkr",
            }
        )
        .sort_values("vehicle_type")
    )

def add_stop_alias(
    stop_id: int,
    alias_text: str,
    language: str = "en",
    is_ambiguous: bool = False,
    source: str = "admin",
    db_path: Path = DB_PATH,
) -> Tuple[bool, str]:
    clean = alias_text.strip()
    norm = normalize_text(clean)
    if not clean or not norm:
        return False, "Alias text cannot be empty."
    with _connect(db_path) as conn:
        exists = conn.execute("SELECT id FROM stops WHERE id = ?", (stop_id,)).fetchone()
        if not exists:
            return False, "Selected stop does not exist."
        conn.execute(
            """
            INSERT OR IGNORE INTO stop_aliases (stop_id, alias_text, alias_norm, language, is_ambiguous, source)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (stop_id, clean, norm, language, 1 if is_ambiguous else 0, source),
        )
    return True, f"Saved alias '{clean}'."


def add_or_update_stop_admin(
    canonical_name: str,
    area_name: str = "",
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    verification_status: str = "Unverified",
    notes: str = "",
    stop_id: Optional[int] = None,
    db_path: Path = DB_PATH,
) -> Tuple[bool, str]:
    name = canonical_name.strip()
    if not name:
        return False, "Stop name is required."
    if (latitude is None) != (longitude is None):
        return False, "Provide both latitude and longitude, or leave both blank."
    if latitude is not None and not (-90.0 <= latitude <= 90.0):
        return False, "Latitude must be between -90 and 90."
    if longitude is not None and not (-180.0 <= longitude <= 180.0):
        return False, "Longitude must be between -180 and 180."

    now = _now_iso()
    with _connect(db_path) as conn:
        if stop_id is not None:
            old = conn.execute("SELECT canonical_name, verification_status FROM stops WHERE id = ?", (stop_id,)).fetchone()
            if not old:
                return False, "Stop not found."
            acc = "admin_entered" if latitude is not None else "missing"
            conn.execute(
                """
                UPDATE stops
                SET canonical_name = ?, area_name = ?, latitude = ?, longitude = ?,
                    coordinate_accuracy = ?, verification_status = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (name, area_name.strip(), latitude, longitude, acc, verification_status, notes.strip(), now, stop_id),
            )
            conn.execute(
                "INSERT OR IGNORE INTO stop_aliases (stop_id, alias_text, alias_norm, language, is_ambiguous, source) VALUES (?, ?, ?, 'en', 0, 'admin')",
                (stop_id, name, normalize_text(name)),
            )
            conn.execute(
                """
                INSERT INTO verification_history (entity_type, entity_id, old_status, new_status, changed_by, evidence_note, changed_at)
                VALUES ('stop', ?, ?, ?, 'admin', ?, ?)
                """,
                (str(stop_id), str(old["verification_status"]), verification_status, notes.strip(), now),
            )
            return True, f"Updated stop '{name}'."

        s_key = canonical_stop_key(name)
        src_id = _ensure_data_source_conn(conn, source_key="admin_manual", name="Admin Manual Entry", license="Local Admin Entry")
        _upsert_stop_conn(
            conn,
            stop_key=s_key,
            canonical_name=name,
            area_name=area_name.strip(),
            latitude=latitude,
            longitude=longitude,
            coordinate_accuracy="admin_entered" if latitude is not None else "missing",
            source_id=src_id,
            verification_status=verification_status,
            notes=notes.strip(),
            register_aliases=True,
        )
    return True, f"Added/updated stop '{name}'."


def build_verified_walking_transfers(
    max_distance_meters: float = 250.0,
    db_path: Path = DB_PATH,
) -> int:
    """Create coordinate-derived proximity candidates, never as pedestrian-verified links."""
    with _connect(db_path) as conn:
        stops = conn.execute(
            """
            SELECT DISTINCT st.id, st.canonical_name, st.latitude, st.longitude, st.source_id
            FROM stops st
            INNER JOIN route_stops rs ON rs.stop_id = st.id
            INNER JOIN routes r ON r.id = rs.route_id
            WHERE r.is_demo = 0 AND st.latitude IS NOT NULL AND st.longitude IS NOT NULL
            """
        ).fetchall()

        conn.execute(
            """
            DELETE FROM stop_transfers
            WHERE transfer_type = 'walking'
              AND verification_status LIKE 'Coordinate-derived%'
            """
        )
        inserted = 0
        items = [dict(s) for s in stops]
        for i in range(len(items)):
            a = items[i]
            for j in range(i + 1, len(items)):
                b = items[j]
                # Fast bounding box pre-filter (~350 m)
                if abs(a["latitude"] - b["latitude"]) > 0.0035 or abs(a["longitude"] - b["longitude"]) > 0.0035:
                    continue
                dist = haversine_meters(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
                if 1.0 <= dist <= max_distance_meters:
                    dist_r = round(dist, 1)
                    note_ab = f"Walk ~{dist_r:.0f} m from {a['canonical_name']} to {b['canonical_name']} (computed from dataset GPS coordinates)."
                    note_ba = f"Walk ~{dist_r:.0f} m from {b['canonical_name']} to {a['canonical_name']} (computed from dataset GPS coordinates)."
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO stop_transfers (from_stop_id, to_stop_id, transfer_type, distance_meters, walking_note, verification_status, source_id)
                        VALUES (?, ?, 'walking', ?, ?, 'Coordinate-derived, not pedestrian-verified', ?)
                        """,
                        (a["id"], b["id"], dist_r, note_ab, a["source_id"]),
                    )
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO stop_transfers (from_stop_id, to_stop_id, transfer_type, distance_meters, walking_note, verification_status, source_id)
                        VALUES (?, ?, 'walking', ?, ?, 'Coordinate-derived, not pedestrian-verified', ?)
                        """,
                        (b["id"], a["id"], dist_r, note_ba, b["source_id"]),
                    )
                    inserted += 2
    return inserted


def get_walking_transfers(db_path: Path = DB_PATH) -> List[Dict[str, object]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT t.from_stop_id, t.to_stop_id, t.distance_meters, t.walking_note, t.verification_status,
                   s1.canonical_name AS from_name, s2.canonical_name AS to_name
            FROM stop_transfers t
            INNER JOIN stops s1 ON s1.id = t.from_stop_id
            INNER JOIN stops s2 ON s2.id = t.to_stop_id
            """
        ).fetchall()
    return [dict(r) for r in rows]


def update_route_metadata(
    route_code: str,
    route_name: str,
    bidirectional: bool,
    fare_pkr: Optional[float],
    fare_verified: bool,
    fare_note: str,
    is_demo: bool,
    verification_status: str,
    source_name: str,
    data_category: Optional[str] = None,
    operating_status: Optional[str] = None,
    evidence_note: str = "",
    db_path: Path = DB_PATH,
) -> Tuple[bool, str]:
    """Update metadata, verification status, fare, and audit history for a route."""
    clean_code = route_code.strip().upper()
    if not clean_code or not route_name.strip():
        return False, "Route code and route name are required."
    if fare_pkr is not None and fare_pkr < 0:
        return False, "Fare cannot be negative."
    if fare_verified and (fare_pkr is None or fare_pkr <= 0):
        return False, "To mark a fare as verified, enter a positive PKR fare amount."
    if fare_verified and is_demo:
        return False, "Demo routes cannot have verified fares. Mark the route as non-demo with a real source first."

    chosen_cat = data_category if data_category in DATA_CATEGORIES else ("Demo" if is_demo else "Unverified")
    if chosen_cat == "Independently verified" and not evidence_note.strip() and not source_name.strip():
        return False, "Provide an evidence note or source before marking a route 'Independently verified'."

    now = _now_iso()
    with _connect(db_path) as conn:
        old = conn.execute("SELECT verification_status, data_category FROM routes WHERE route_code = ?", (clean_code,)).fetchone()
        if not old:
            return False, f"Route '{clean_code}' not found."
        last_verified = now[:10] if chosen_cat == "Independently verified" else ""
        cur = conn.execute(
            """
            UPDATE routes
            SET route_name = ?, bidirectional = ?, direction = ?,
                fare_pkr = ?, fare_verified = ?, fare_note = ?,
                is_demo = ?, data_category = ?, operating_status = COALESCE(?, operating_status),
                verification_status = ?, source_name = ?,
                last_verified_date = CASE WHEN ? != '' THEN ? ELSE last_verified_date END,
                updated_at = ?
            WHERE route_code = ?
            """,
            (
                route_name.strip(),
                1 if bidirectional else 0,
                "Bidirectional" if bidirectional else "One-way",
                fare_pkr,
                1 if fare_verified else 0,
                fare_note.strip(),
                1 if is_demo else 0,
                chosen_cat,
                operating_status,
                verification_status.strip() or chosen_cat,
                source_name.strip(),
                last_verified,
                last_verified,
                now,
                clean_code,
            ),
        )
        if cur.rowcount == 0:
            return False, f"Route '{clean_code}' not found."
        conn.execute(
            """
            INSERT INTO verification_history (entity_type, entity_id, old_status, new_status, changed_by, evidence_note, changed_at)
            VALUES ('route', ?, ?, ?, 'admin', ?, ?)
            """,
            (clean_code, str(old["data_category"] or old["verification_status"]), chosen_cat, evidence_note.strip() or source_name.strip(), now),
        )
    return True, f"Updated route '{clean_code}'."


def delete_route(route_code: str, db_path: Path = DB_PATH) -> Tuple[bool, str]:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM routes WHERE route_code = ?", (route_code.strip().upper(),))
        if cur.rowcount == 0:
            return False, f"Route '{route_code}' was not found."
    return True, f"Deleted route '{route_code}'."


def build_csv_template() -> bytes:
    sample = pd.DataFrame(
        [
            {
                "route_code": "MY-BUS-01",
                "route_name": "Example Route (Replace With Real Data)",
                "vehicle_type": "Bus",
                "stop_order": 1,
                "stop_name": "Stop A",
                "area_name": "Area A",
                "latitude": 24.8608,
                "longitude": 67.0104,
                "bidirectional": 1,
                "fare_pkr": "",
                "fare_verified": 0,
                "fare_note": "Add official verified fare only",
                "is_demo": 0,
                "data_category": "Unverified",
                "operating_status": "Unknown",
                "verification_status": "Unverified",
                "source_name": "Your source name here",
                "source_url": "",
            }
        ],
        columns=REQUIRED_ROUTE_CSV_COLUMNS,
    )
    return sample.to_csv(index=False).encode("utf-8")


def export_routes_csv(
    vehicle_type: Optional[str] = None,
    include_demo: bool = True,
    db_path: Path = DB_PATH,
) -> bytes:
    df = load_routes_flat_df(vehicle_type=vehicle_type, include_demo=include_demo, db_path=db_path)
    if df.empty:
        return build_csv_template()
    export_cols = [c for c in REQUIRED_ROUTE_CSV_COLUMNS if c in df.columns]
    return df[export_cols].to_csv(index=False).encode("utf-8")


def save_recent_search(origin: str, destination: str, db_path: Path = DB_PATH) -> None:
    now = _now_iso()
    with _connect(db_path) as conn:
        conn.execute(
            """
            DELETE FROM recent_searches
            WHERE origin_name = ? AND destination_name = ?
            """,
            (origin, destination),
        )
        conn.execute(
            "INSERT INTO recent_searches (origin_name, destination_name, searched_at) VALUES (?, ?, ?)",
            (origin, destination, now),
        )
        conn.execute(
            "DELETE FROM recent_searches WHERE id NOT IN (SELECT id FROM recent_searches ORDER BY searched_at DESC LIMIT 8)"
        )


def get_recent_searches(limit: int = 8, db_path: Path = DB_PATH) -> List[Dict[str, object]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT origin_name, destination_name, searched_at FROM recent_searches ORDER BY searched_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def add_favourite(
    favourite_type: str,
    origin: str = "",
    destination: str = "",
    route_code: str = "",
    label: str = "",
    db_path: Path = DB_PATH,
) -> Tuple[bool, str]:
    if favourite_type not in {"location", "journey", "route"}:
        return False, "Invalid favourite type."
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO passenger_favourites
                (favourite_type, origin_name, destination_name, route_code, label, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (favourite_type, origin, destination, route_code, label or origin or route_code, _now_iso()),
        )
    return True, "Saved to favourites."


def get_favourites(db_path: Path = DB_PATH) -> List[Dict[str, object]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT id, favourite_type, origin_name, destination_name, route_code, label, created_at "
            "FROM passenger_favourites ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def remove_favourite(favourite_id: int, db_path: Path = DB_PATH) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM passenger_favourites WHERE id = ?", (favourite_id,))


def submit_passenger_feedback(
    feedback_type: str,
    message: str,
    route_code: str = "",
    stop_name: str = "",
    current_information: str = "",
    suggested_correction: str = "",
    evidence_url: str = "",
    db_path: Path = DB_PATH,
) -> Tuple[bool, str]:
    clean = message.strip()
    if len(clean) < 3:
        return False, "Please enter a little more detail."
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO passenger_feedback
                (feedback_type, route_code, stop_name, message, status, created_at,
                 current_information, suggested_correction, evidence_url)
            VALUES (?, ?, ?, ?, 'Open', ?, ?, ?, ?)
            """,
            (
                feedback_type,
                route_code,
                stop_name,
                clean,
                _now_iso(),
                current_information.strip(),
                suggested_correction.strip(),
                evidence_url.strip(),
            ),
        )
    return True, "Feedback submitted for data review."


def get_passenger_feedback_queue(
    include_resolved: bool = False,
    db_path: Path = DB_PATH,
) -> List[Dict[str, object]]:
    """Read community corrections for the isolated moderation queue."""
    with _connect(db_path) as conn:
        if include_resolved:
            rows = conn.execute(
                "SELECT * FROM passenger_feedback ORDER BY created_at DESC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM passenger_feedback WHERE status = 'Open' ORDER BY created_at DESC"
            ).fetchall()
    return [dict(row) for row in rows]


def moderate_passenger_feedback(
    feedback_id: int,
    status: str,
    admin_note: str = "",
    db_path: Path = DB_PATH,
) -> Tuple[bool, str]:
    """Approve or reject a community correction without changing verification status."""
    clean_status = str(status or "").strip()
    if clean_status not in {"Approved", "Rejected", "Open"}:
        return False, "Invalid moderation status."
    with _connect(db_path) as conn:
        exists = conn.execute(
            "SELECT id FROM passenger_feedback WHERE id = ?", (int(feedback_id),)
        ).fetchone()
        if not exists:
            return False, "Correction report was not found."
        conn.execute(
            """
            UPDATE passenger_feedback
            SET status = ?, admin_note = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (clean_status, admin_note.strip(), _now_iso(), int(feedback_id)),
        )
    return True, f"Correction report marked {clean_status.lower()}."


def export_sqlite_backup(db_path: Path = DB_PATH, dest_dir: Path = BACKUPS_DIR) -> Tuple[bool, str, Optional[Path]]:
    """Create a timestamped copy of the SQLite database file."""
    if not db_path.exists():
        return False, "Database file does not exist yet.", None
    dest_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = dest_dir / f"karachi_transit_backup_{ts}.db"
    shutil.copy2(db_path, target)
    return True, f"Backup saved to {target.name}", target


def get_data_sources(db_path: Path = DB_PATH) -> pd.DataFrame:
    with _connect(db_path) as conn:
        return pd.read_sql_query(
            "SELECT source_key, name, publisher, doi, license, publication_date, url, attribution_text, imported_at FROM data_sources ORDER BY id",
            conn,
        )


def get_verification_history(limit: int = 100, db_path: Path = DB_PATH) -> pd.DataFrame:
    with _connect(db_path) as conn:
        return pd.read_sql_query(
            "SELECT entity_type, entity_id, old_status, new_status, changed_by, evidence_note, changed_at FROM verification_history ORDER BY id DESC LIMIT ?",
            conn,
            params=(limit,),
        )


def get_data_quality_report(db_path: Path = DB_PATH) -> Dict[str, object]:
    """Compute comprehensive network quality metrics for Admin Tools."""
    with _connect(db_path) as conn:
        by_type = {vt: 0 for vt in VEHICLE_TYPES}
        for row in conn.execute("SELECT vehicle_type, COUNT(*) AS cnt FROM routes WHERE is_demo = 0 GROUP BY vehicle_type").fetchall():
            if row["vehicle_type"] in by_type:
                by_type[row["vehicle_type"]] = int(row["cnt"])

        by_cat = {cat: 0 for cat in DATA_CATEGORIES}
        for row in conn.execute("SELECT data_category, COUNT(*) AS cnt FROM routes GROUP BY data_category").fetchall():
            cat = str(row["data_category"] or "Unverified")
            by_cat[cat] = by_cat.get(cat, 0) + int(row["cnt"])

        total_routes_all = int(conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0])
        real_routes = int(conn.execute("SELECT COUNT(*) FROM routes WHERE is_demo = 0").fetchone()[0])
        demo_routes = total_routes_all - real_routes
        total_stops = int(conn.execute("SELECT COUNT(*) FROM stops").fetchone()[0])
        stops_with_coords = int(conn.execute("SELECT COUNT(*) FROM stops WHERE latitude IS NOT NULL AND longitude IS NOT NULL").fetchone()[0])
        stops_missing_coords = total_stops - stops_with_coords

        missing_coords_stops = [
            dict(r)
            for r in conn.execute(
                "SELECT id, canonical_name, verification_status FROM stops WHERE latitude IS NULL OR longitude IS NULL ORDER BY canonical_name"
            ).fetchall()
        ]
        routes_missing_stops = [
            dict(r)
            for r in conn.execute(
                """
                SELECT r.route_code, r.route_name, r.vehicle_type, COUNT(rs.id) AS stop_count
                FROM routes r
                LEFT JOIN route_stops rs ON rs.route_id = r.id
                WHERE r.is_demo = 0
                GROUP BY r.id
                HAVING stop_count < 3
                """
            ).fetchall()
        ]
        routes_with_missing_coords = [
            dict(r)
            for r in conn.execute(
                """
                SELECT r.route_code, r.route_name, r.vehicle_type,
                       COUNT(rs.id) AS total_stops,
                       SUM(CASE WHEN COALESCE(st.latitude, rs.latitude) IS NULL THEN 1 ELSE 0 END) AS missing_coord_stops
                FROM routes r
                LEFT JOIN route_stops rs ON rs.route_id = r.id
                LEFT JOIN stops st ON st.id = rs.stop_id
                WHERE r.is_demo = 0
                GROUP BY r.id
                HAVING missing_coord_stops > 0
                ORDER BY missing_coord_stops DESC
                """
            ).fetchall()
        ]
        dup_stop_names = [
            dict(r)
            for r in conn.execute(
                """
                SELECT LOWER(canonical_name) AS name_l, COUNT(*) AS cnt, GROUP_CONCAT(stop_key, ', ') AS keys
                FROM stops
                GROUP BY LOWER(canonical_name)
                HAVING cnt > 1
                """
            ).fetchall()
        ]
        walking_transfer_count = int(conn.execute("SELECT COUNT(*) FROM stop_transfers").fetchone()[0])
        alias_count = int(conn.execute("SELECT COUNT(*) FROM stop_aliases").fetchone()[0])
        verified_fares = int(conn.execute("SELECT COUNT(*) FROM routes WHERE fare_verified = 1 AND is_demo = 0").fetchone()[0])

    # Flag suspicious coordinates far from greater Karachi (e.g. accidental swaps)
    return {
        "total_routes_all": total_routes_all,
        "real_routes": real_routes,
        "demo_routes": demo_routes,
        "by_type": by_type,
        "by_category": by_cat,
        "total_stops": total_stops,
        "stops_with_coords": stops_with_coords,
        "stops_missing_coords": stops_missing_coords,
        "missing_coords_stops": missing_coords_stops,
        "routes_missing_stops": routes_missing_stops,
        "routes_with_missing_coords": routes_with_missing_coords,
        "duplicate_stop_names": dup_stop_names,
        "verified_fares": verified_fares,
        "alias_count": alias_count,
        "walking_transfer_count": walking_transfer_count,
        "records_needing_review": by_cat.get("Unverified", 0) + by_cat.get("Source-published", 0),
    }


def seed_alerts_from_csv(csv_path: Path, db_path: Path = DB_PATH) -> int:
    df = pd.read_csv(csv_path)
    inserted = 0
    with _connect(db_path) as conn:
        for _, row in df.iterrows():
            conn.execute(
                """
                INSERT INTO alerts (
                    title, description, location, source, published_at,
                    expires_at, severity, is_verified, is_demo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _clean_text(row.get("title")),
                    _clean_text(row.get("description")),
                    _clean_text(row.get("location")),
                    _clean_text(row.get("source")),
                    _clean_text(row.get("published_at"), _now_iso()),
                    _clean_text(row.get("expires_at"), _now_iso()),
                    _clean_text(row.get("severity"), "Medium"),
                    _clean_bool_int(row.get("is_verified"), 0),
                    _clean_bool_int(row.get("is_demo"), 1),
                ),
            )
            inserted += 1
    return inserted


def add_alert(
    title: str,
    description: str,
    location: str,
    source: str,
    published_at: str,
    expires_at: str,
    severity: str = "Medium",
    is_verified: bool = True,
    is_demo: bool = False,
    db_path: Path = DB_PATH,
) -> Tuple[bool, str]:
    if not title.strip() or not description.strip() or not location.strip():
        return False, "Title, description, and location are required."
    if is_verified and not source.strip():
        return False, "A verifiable source (e.g., official traffic police post or URL) is required for verified alerts."
    if is_verified and is_demo:
        return False, "An alert cannot be both Demo and Verified."

    try:
        pub_dt = datetime.fromisoformat(published_at.strip())
        exp_dt = datetime.fromisoformat(expires_at.strip())
    except ValueError:
        return False, "Published and expiry times must be valid ISO date-time strings (YYYY-MM-DDTHH:MM:SS)."
    if exp_dt <= pub_dt:
        return False, "Expiry time must be after the publication time."

    clean_severity = severity if severity in ("Low", "Medium", "High") else "Medium"
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO alerts (
                title, description, location, source, published_at,
                expires_at, severity, is_verified, is_demo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                title.strip(),
                description.strip(),
                location.strip(),
                source.strip() or "Unspecified",
                pub_dt.replace(microsecond=0).isoformat(),
                exp_dt.replace(microsecond=0).isoformat(),
                clean_severity,
                1 if is_verified else 0,
                1 if is_demo else 0,
            ),
        )
    return True, "Alert added successfully."


def get_alerts(
    include_expired: bool = False,
    verified_only: bool = False,
    reference_time: Optional[datetime] = None,
    db_path: Path = DB_PATH,
) -> List[Dict[str, object]]:
    now = reference_time or datetime.now()
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM alerts ORDER BY is_verified DESC, published_at DESC, id DESC"
        ).fetchall()

    results: List[Dict[str, object]] = []
    for row in rows:
        item = dict(row)
        try:
            exp_dt = datetime.fromisoformat(str(item["expires_at"]))
            is_expired = exp_dt < now
        except ValueError:
            is_expired = False
        item["is_expired"] = is_expired
        item["verification_label"] = "VERIFIED ALERT" if item["is_verified"] == 1 else "DEMO ALERT, NOT VERIFIED"
        if verified_only and item["is_verified"] != 1:
            continue
        if not include_expired and is_expired:
            continue
        results.append(item)
    return results


def delete_alert(alert_id: int, db_path: Path = DB_PATH) -> Tuple[bool, str]:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
        if cur.rowcount == 0:
            return False, "Alert not found."
    return True, "Alert deleted."


def get_database_stats(db_path: Path = DB_PATH) -> Dict[str, object]:
    """Return high-level counts distinguishing real vs demo records clearly."""
    with _connect(db_path) as conn:
        by_type = {vt: 0 for vt in VEHICLE_TYPES}
        for row in conn.execute(
            "SELECT vehicle_type, COUNT(*) AS cnt FROM routes WHERE is_demo = 0 GROUP BY vehicle_type"
        ).fetchall():
            if row["vehicle_type"] in by_type:
                by_type[row["vehicle_type"]] = int(row["cnt"])

        real_routes = int(conn.execute("SELECT COUNT(*) FROM routes WHERE is_demo = 0").fetchone()[0])
        demo_routes = int(conn.execute("SELECT COUNT(*) FROM routes WHERE is_demo = 1").fetchone()[0])
        verified_routes = int(
            conn.execute("SELECT COUNT(*) FROM routes WHERE data_category = 'Independently verified'").fetchone()[0]
        )
        source_published_routes = int(
            conn.execute("SELECT COUNT(*) FROM routes WHERE data_category = 'Source-published'").fetchone()[0]
        )
        unverified_routes = int(
            conn.execute("SELECT COUNT(*) FROM routes WHERE data_category = 'Unverified'").fetchone()[0]
        )

        # When real routes exist, KPI "total_routes" counts real routes separately from demo
        if real_routes > 0:
            unique_stops = int(
                conn.execute(
                    """
                    SELECT COUNT(DISTINCT rs.stop_id)
                    FROM route_stops rs
                    INNER JOIN routes r ON r.id = rs.route_id
                    WHERE r.is_demo = 0 AND rs.stop_id IS NOT NULL
                    """
                ).fetchone()[0]
            )
            geocoded_stops = int(
                conn.execute(
                    """
                    SELECT COUNT(DISTINCT st.id)
                    FROM stops st
                    INNER JOIN route_stops rs ON rs.stop_id = st.id
                    INNER JOIN routes r ON r.id = rs.route_id
                    WHERE r.is_demo = 0 AND st.latitude IS NOT NULL AND st.longitude IS NOT NULL
                    """
                ).fetchone()[0]
            )
        else:
            unique_stops = int(conn.execute("SELECT COUNT(DISTINCT stop_name) FROM route_stops").fetchone()[0])
            geocoded_stops = int(
                conn.execute("SELECT COUNT(*) FROM stops WHERE latitude IS NOT NULL AND longitude IS NOT NULL").fetchone()[0]
            )
            for row in conn.execute("SELECT vehicle_type, COUNT(*) AS cnt FROM routes GROUP BY vehicle_type").fetchall():
                if row["vehicle_type"] in by_type:
                    by_type[row["vehicle_type"]] = int(row["cnt"])

    active_alerts = get_alerts(include_expired=False, db_path=db_path)
    verified_alerts = sum(1 for a in active_alerts if a["is_verified"] == 1)

    return {
        "total_routes": real_routes if real_routes > 0 else demo_routes,
        "real_routes": real_routes,
        "demo_routes": demo_routes,
        "verified_routes": verified_routes,
        "source_published_routes": source_published_routes,
        "unverified_routes": unverified_routes,
        "by_type": by_type,
        "unique_stops": unique_stops,
        "geocoded_stops": geocoded_stops,
        "active_alerts": len(active_alerts),
        "verified_alerts": verified_alerts,
    }
