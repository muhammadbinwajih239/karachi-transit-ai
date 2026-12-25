"""Tests for SQLite database, CSV validation/import, and alerts expiry."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

from src.database import (
    add_alert,
    delete_alert,
    delete_route,
    get_alerts,
    get_database_stats,
    import_routes_dataframe,
    init_db,
    load_routes_flat_df,
    load_routes_summary_df,
    update_route_metadata,
)


def test_init_db_seeds_separate_vehicle_types_as_demo(tmp_path: Path) -> None:
    db_file = tmp_path / "test_transit.db"
    init_db(db_path=db_file, seed_demo=True)

    stats = get_database_stats(db_path=db_file)
    assert stats["by_type"]["Bus"] >= 2
    assert stats["by_type"]["Minibus"] >= 2
    assert stats["by_type"]["Coach"] >= 1
    assert stats["by_type"]["Chinchi"] >= 2
    assert stats["verified_routes"] == 0
    assert stats["demo_routes"] == stats["total_routes"]

    summary = load_routes_summary_df(db_path=db_file)
    assert (summary["is_demo"] == 1).all()
    assert (summary["fare_verified"] == 0).all()
    assert summary["verification_status"].str.contains("DEMO DATA").all()


def test_csv_import_validation_and_update(tmp_path: Path) -> None:
    db_file = tmp_path / "test_transit.db"
    init_db(db_path=db_file, seed_demo=False)

    # Invalid coordinates should fail cleanly
    bad_df = pd.DataFrame(
        [
            {
                "route_code": "V-01",
                "route_name": "Test Verified Bus",
                "vehicle_type": "Bus",
                "stop_order": 1,
                "stop_name": "Point A",
                "latitude": 999.0,
                "longitude": 67.0,
            }
        ]
    )
    ok, msg, count = import_routes_dataframe(bad_df, db_path=db_file)
    assert not ok
    assert count == 0
    assert "latitude" in msg.lower()

    # Duplicate stop_order should fail
    dup_df = pd.DataFrame(
        [
            {
                "route_code": "V-01",
                "route_name": "Test Verified Bus",
                "vehicle_type": "Bus",
                "stop_order": 1,
                "stop_name": "Point A",
                "latitude": 24.85,
                "longitude": 67.01,
            },
            {
                "route_code": "V-01",
                "route_name": "Test Verified Bus",
                "vehicle_type": "Bus",
                "stop_order": 1,
                "stop_name": "Point B",
                "latitude": 24.86,
                "longitude": 67.02,
            },
        ]
    )
    ok, msg, count = import_routes_dataframe(dup_df, db_path=db_file)
    assert not ok
    assert "duplicate" in msg.lower()

    # Valid verified route import
    good_df = pd.DataFrame(
        [
            {
                "route_code": "V-01",
                "route_name": "Test Verified Bus",
                "vehicle_type": "Bus",
                "stop_order": 1,
                "stop_name": "Point A",
                "area_name": "Central",
                "latitude": 24.85,
                "longitude": 67.01,
                "bidirectional": 1,
                "fare_pkr": 50,
                "fare_verified": 1,
                "fare_note": "Official test fare",
                "is_demo": 0,
                "verification_status": "VERIFIED TEST",
                "source_name": "Official Notice",
            },
            {
                "route_code": "V-01",
                "route_name": "Test Verified Bus",
                "vehicle_type": "Bus",
                "stop_order": 2,
                "stop_name": "Point B",
                "area_name": "East",
                "latitude": 24.86,
                "longitude": 67.02,
                "bidirectional": 1,
                "fare_pkr": 50,
                "fare_verified": 1,
                "fare_note": "Official test fare",
                "is_demo": 0,
                "verification_status": "VERIFIED TEST",
                "source_name": "Official Notice",
            },
        ]
    )
    ok, msg, count = import_routes_dataframe(good_df, db_path=db_file)
    assert ok
    assert count == 1

    loaded = load_routes_flat_df(vehicle_type="Bus", db_path=db_file)
    assert len(loaded) == 2
    assert int(loaded.iloc[0]["fare_verified"]) == 1

    # Demo routes cannot have verified fares
    ok_upd, msg_upd = update_route_metadata(
        route_code="V-01",
        route_name="Test Verified Bus",
        bidirectional=True,
        fare_pkr=50.0,
        fare_verified=True,
        fare_note="Attempt invalid combo",
        is_demo=True,
        verification_status="DEMO DATA, NOT VERIFIED",
        source_name="Demo",
        db_path=db_file,
    )
    assert not ok_upd
    assert "demo" in msg_upd.lower()

    ok_del, _ = delete_route("V-01", db_path=db_file)
    assert ok_del
    assert load_routes_flat_df(db_path=db_file).empty


def test_alerts_expiry_and_verified_source_check(tmp_path: Path) -> None:
    db_file = tmp_path / "test_alerts.db"
    init_db(db_path=db_file, seed_demo=True)

    ref_time = datetime(2026, 12, 26, 12, 0, 0)
    active = get_alerts(include_expired=False, reference_time=ref_time, db_path=db_file)
    all_alerts = get_alerts(include_expired=True, reference_time=ref_time, db_path=db_file)
    assert len(active) == 2
    assert len(all_alerts) == 3

    # Verified alert without source must be rejected
    ok_bad, msg_bad = add_alert(
        title="Roadwork",
        description="Lane closed",
        location="Saddar",
        source="",
        published_at="2026-12-26T10:00:00",
        expires_at="2026-12-27T10:00:00",
        severity="High",
        is_verified=True,
        is_demo=False,
        db_path=db_file,
    )
    assert not ok_bad
    assert "source" in msg_bad.lower()

    # Valid verified alert succeeds and shows before demo alerts
    ok_good, _ = add_alert(
        title="Official Advisory",
        description="Verified diversion at Tariq Road",
        location="Tariq Road",
        source="Karachi Traffic Police Official Notice",
        published_at="2026-12-26T10:00:00",
        expires_at="2026-12-27T10:00:00",
        severity="High",
        is_verified=True,
        is_demo=False,
        db_path=db_file,
    )
    assert ok_good

    verified_only = get_alerts(
        include_expired=False,
        verified_only=True,
        reference_time=ref_time,
        db_path=db_file,
    )
    assert len(verified_only) == 1
    assert verified_only[0]["verification_label"] == "VERIFIED ALERT"

    ok_del, _ = delete_alert(int(verified_only[0]["id"]), db_path=db_file)
    assert ok_del
