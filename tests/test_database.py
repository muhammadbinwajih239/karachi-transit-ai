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
    get_data_quality_report,
    get_walking_transfers,
    build_verified_walking_transfers,
    save_recent_search,
    get_recent_searches,
    add_favourite,
    get_favourites,
    submit_passenger_feedback,
    get_public_routes_directory,
    get_public_areas_directory,
    get_area_routes,
    get_public_fare_summary,
    get_passenger_feedback_queue,
    moderate_passenger_feedback,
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


def test_passenger_features_store_recent_favourites_and_feedback(tmp_path: Path) -> None:
    db_file = tmp_path / "passenger.db"
    init_db(db_path=db_file, seed_demo=True)

    save_recent_search("Saddar", "NIPA Chowrangi", db_path=db_file)
    recent = get_recent_searches(db_path=db_file)
    assert recent[0]["origin_name"] == "Saddar"

    ok, _ = add_favourite(
        favourite_type="journey",
        origin="Saddar",
        destination="NIPA Chowrangi",
        db_path=db_file,
    )
    assert ok
    assert get_favourites(db_path=db_file)

    ok, _ = submit_passenger_feedback(
        feedback_type="Suggest missing stop",
        stop_name="Test Stop",
        message="Please verify this stop.",
        db_path=db_file,
    )
    assert ok


def test_public_directory_and_correction_moderation(tmp_path: Path) -> None:
    db_file = tmp_path / "public.db"
    init_db(db_path=db_file, seed_demo=True)
    df = pd.DataFrame(
        [
            {"route_code": "PUBLIC-1", "route_name": "Test Real Route", "vehicle_type": "Bus",
             "stop_order": 1, "stop_name": "Saddar", "area_name": "Saddar",
             "latitude": 24.854, "longitude": 67.017, "fare_pkr": None,
             "fare_verified": 0, "is_demo": 0, "data_category": "Unverified",
             "verification_status": "Unverified", "source_name": "Test"},
            {"route_code": "PUBLIC-1", "route_name": "Test Real Route", "vehicle_type": "Bus",
             "stop_order": 2, "stop_name": "NIPA Chowrangi", "area_name": "Gulshan",
             "latitude": 24.918, "longitude": 67.097, "fare_pkr": None,
             "fare_verified": 0, "is_demo": 0, "data_category": "Unverified",
             "verification_status": "Unverified", "source_name": "Test"},
        ]
    )
    ok, _, _ = import_routes_dataframe(df, db_path=db_file)
    assert ok
    routes = get_public_routes_directory(query="PUBLIC", db_path=db_file)
    assert [route["route_code"] for route in routes] == ["PUBLIC-1"]
    areas = get_public_areas_directory(query="Saddar", db_path=db_file)
    assert areas
    area_routes = get_area_routes("Saddar", db_path=db_file)
    assert area_routes
    assert get_public_fare_summary(db_path=db_file).empty

    ok, _ = submit_passenger_feedback(
        feedback_type="Incorrect route",
        route_code="PUBLIC-1",
        stop_name="Saddar",
        message="Please review the route sequence.",
        current_information="Old sequence",
        suggested_correction="Corrected sequence",
        evidence_url="https://example.org/evidence",
        db_path=db_file,
    )
    assert ok
    queue = get_passenger_feedback_queue(db_path=db_file)
    assert queue and queue[0]["suggested_correction"] == "Corrected sequence"
    ok, _ = moderate_passenger_feedback(queue[0]["id"], "Approved", "Reviewed", db_path=db_file)
    assert ok
    assert get_passenger_feedback_queue(db_path=db_file) == []


def test_coordinate_walking_links_are_not_marked_verified(tmp_path: Path) -> None:
    db_file = tmp_path / "walking.db"
    init_db(db_path=db_file, seed_demo=False)
    df = pd.DataFrame(
        [
            {"route_code": "A", "route_name": "A", "vehicle_type": "Bus", "stop_order": 1, "stop_name": "Alpha", "latitude": 24.85, "longitude": 67.01, "is_demo": 0, "data_category": "Unverified", "verification_status": "Unverified"},
            {"route_code": "A", "route_name": "A", "vehicle_type": "Bus", "stop_order": 2, "stop_name": "Beta", "latitude": 24.851, "longitude": 67.011, "is_demo": 0, "data_category": "Unverified", "verification_status": "Unverified"},
            {"route_code": "B", "route_name": "B", "vehicle_type": "Bus", "stop_order": 1, "stop_name": "Gamma", "latitude": 24.852, "longitude": 67.012, "is_demo": 0, "data_category": "Unverified", "verification_status": "Unverified"},
        ]
    )
    ok, _, _ = import_routes_dataframe(df, db_path=db_file)
    assert ok
    build_verified_walking_transfers(max_distance_meters=250.0, db_path=db_file)
    links = get_walking_transfers(db_path=db_file)
    assert links
    assert all(link["verification_status"].startswith("Coordinate-derived") for link in links)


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
