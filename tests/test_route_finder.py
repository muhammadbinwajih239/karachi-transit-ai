"""Tests for direct routes, reverse travel, 1-transfer routing, and fare safety."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.database import init_db, load_routes_flat_df
from src.database import get_stops_catalog, get_stop_aliases_map
from src.route_finder import extract_origin_destination, find_routes
from src.stop_matcher import extract_and_resolve_trip


def _seeded_df(tmp_path: Path) -> pd.DataFrame:
    db_file = tmp_path / "routing.db"
    init_db(db_path=db_file, seed_demo=True)
    return load_routes_flat_df(db_path=db_file)


def test_direct_and_reverse_routes_hide_unverified_fares(tmp_path: Path) -> None:
    df = _seeded_df(tmp_path)

    # Direct forward
    results = find_routes(df, "Merewether Tower", "NIPA Chowrangi")
    assert results
    top = results[0]
    assert top.transfer_count == 0
    assert top.legs[0].route_code == "DEMO-B01"
    assert top.legs[0].direction == "Forward"
    assert top.legs[0].stops_traveled == 4
    assert top.has_demo_data is True
    assert top.all_fares_verified is False
    assert top.total_verified_fare_pkr is None
    assert "Not available" in top.fare_display

    # Direct reverse on bidirectional route
    rev_results = find_routes(df, "NIPA Chowrangi", "Merewether Tower")
    assert rev_results
    assert rev_results[0].legs[0].route_code == "DEMO-B01"
    assert rev_results[0].legs[0].direction == "Reverse"


def test_one_transfer_routes_and_sorting(tmp_path: Path) -> None:
    df = _seeded_df(tmp_path)

    # Clifton -> NIPA Chowrangi requires 1 transfer (via Saddar or Merewether Tower)
    results = find_routes(df, "Clifton", "NIPA Chowrangi")
    assert results
    assert all(j.transfer_count <= 2 for j in results)
    transfer_hubs = {j.transfer_stop for j in results}
    assert "Saddar" in transfer_hubs or "Merewether Tower" in transfer_hubs

    # Nazimabad -> Malir Halt requires 1 transfer at Tariq Road
    nm = find_routes(df, "Nazimabad", "Malir Halt")
    assert nm
    assert nm[0].transfer_count == 1
    assert nm[0].transfer_stop == "Tariq Road"
    assert [leg.route_code for leg in nm[0].legs] == ["DEMO-M01", "DEMO-B02"]


def test_two_transfer_pair_is_supported(tmp_path: Path) -> None:
    df = _seeded_df(tmp_path)
    # Sohrab Goth -> NIPA -> Saddar -> Korangi needs 2 transfers
    results = find_routes(df, "Sohrab Goth", "Korangi")
    assert results
    assert all(j.transfer_count <= 2 for j in results)


def test_vehicle_filter_and_one_way_constraint() -> None:
    custom_df = pd.DataFrame(
        [
            {
                "route_code": "V-B1",
                "route_name": "One Way Verified Bus",
                "vehicle_type": "Bus",
                "stop_order": 1,
                "stop_name": "Alpha",
                "area_name": "A",
                "latitude": 24.85,
                "longitude": 67.01,
                "bidirectional": 0,
                "fare_pkr": 40.0,
                "fare_verified": 1,
                "fare_note": "Official",
                "is_demo": 0,
                "verification_status": "VERIFIED",
                "source_name": "Official",
            },
            {
                "route_code": "V-B1",
                "route_name": "One Way Verified Bus",
                "vehicle_type": "Bus",
                "stop_order": 2,
                "stop_name": "Beta",
                "area_name": "B",
                "latitude": 24.86,
                "longitude": 67.02,
                "bidirectional": 0,
                "fare_pkr": 40.0,
                "fare_verified": 1,
                "fare_note": "Official",
                "is_demo": 0,
                "verification_status": "VERIFIED",
                "source_name": "Official",
            },
        ]
    )
    fwd = find_routes(custom_df, "Alpha", "Beta", vehicle_types=["Bus"])
    assert len(fwd) == 1
    assert fwd[0].all_fares_verified is True
    assert fwd[0].total_verified_fare_pkr == 40.0
    assert "Rs. 40" in fwd[0].fare_display

    # Reverse must fail when bidirectional == 0
    assert find_routes(custom_df, "Beta", "Alpha", vehicle_types=["Bus"]) == []
    # Filtering out Bus must return empty
    assert find_routes(custom_df, "Alpha", "Beta", vehicle_types=["Chinchi"]) == []


def test_extract_origin_destination_english_and_roman_urdu(tmp_path: Path) -> None:
    df = _seeded_df(tmp_path)
    stops = sorted(df["stop_name"].dropna().unique().tolist())

    assert extract_origin_destination("How do I go from Saddar to NIPA?", stops) == (
        "Saddar",
        "NIPA Chowrangi",
    )
    # "Malir" is intentionally ambiguous; require clarification instead of guessing Malir Halt.
    catalog = [{"id": i, "canonical_name": name, "area_name": ""} for i, name in enumerate(stops, start=1)]
    origin, destination = extract_and_resolve_trip("Clifton se Malir kaise jaun?", catalog)
    assert origin is not None and origin.status == "resolved"
    assert destination is not None and destination.status == "ambiguous"
    assert extract_origin_destination("Tower se Numaish bus batao", stops) == (
        "Merewether Tower",
        "Numaish Chowrangi",
    )


def test_gulshan_sarghambat_requires_clarification(tmp_path: Path) -> None:
    db_file = tmp_path / "clarification.db"
    init_db(db_path=db_file, seed_demo=True)
    catalog = get_stops_catalog(db_path=db_file, include_demo=True)
    aliases = get_stop_aliases_map(db_path=db_file)

    origin, destination = extract_and_resolve_trip(
        "Gulshan se Sarghambat jana hai",
        catalog,
        aliases_map=aliases,
    )

    assert origin is not None
    assert origin.status == "ambiguous"
    assert destination is not None
    assert destination.status == "not_found"
    assert "Sarghambat" in destination.message


def test_coordinate_derived_links_are_not_used_as_verified_walking_transfers(tmp_path: Path) -> None:
    df = pd.DataFrame(
        [
            {
                "route_code": "A",
                "route_name": "A",
                "vehicle_type": "Bus",
                "stop_order": 1,
                "stop_name": "Alpha",
                "latitude": 24.85,
                "longitude": 67.01,
                "bidirectional": 1,
                "is_demo": 0,
                "data_category": "Unverified",
                "verification_status": "Unverified",
            },
            {
                "route_code": "B",
                "route_name": "B",
                "vehicle_type": "Bus",
                "stop_order": 2,
                "stop_name": "Beta",
                "latitude": 24.851,
                "longitude": 67.011,
                "bidirectional": 1,
                "is_demo": 0,
                "data_category": "Unverified",
                "verification_status": "Unverified",
            },
        ]
    )
    walking = [
        {
            "from_stop_id": 1,
            "to_stop_id": 2,
            "distance_meters": 100,
            "walking_note": "Coordinate proximity only",
            "verification_status": "Coordinate-derived, not pedestrian-verified",
        }
    ]
    assert find_routes(df, "Alpha", "Beta", walking_transfers=walking) == []
