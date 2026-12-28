"""Smoke tests for Folium maps and every redesigned page/feature in app.py."""

from __future__ import annotations

from pathlib import Path

import folium
from streamlit.testing.v1 import AppTest

from src.config import get_build_identifier
from src.database import get_alerts, init_db, load_routes_flat_df
from src.map_view import build_journey_map, build_network_map
from src.route_finder import find_routes


def _app_path() -> str:
    return str(Path(__file__).resolve().parent.parent / "app.py")


def test_build_identifier_uses_commit_environment_value(monkeypatch) -> None:
    monkeypatch.setenv("GIT_COMMIT", "ABCDEF0123456789")
    assert get_build_identifier() == "abcdef012345"


def test_folium_maps_render_cleanly(tmp_path: Path) -> None:
    db_file = tmp_path / "map.db"
    init_db(db_path=db_file, seed_demo=True)
    df = load_routes_flat_df(db_path=db_file)
    alerts = get_alerts(include_expired=False, db_path=db_file)

    net_map = build_network_map(df)
    assert isinstance(net_map, folium.Map)
    assert "openstreetmap" in net_map._repr_html_().lower()

    transfer_journeys = find_routes(df, "Clifton", "NIPA Chowrangi")
    assert transfer_journeys
    j_html = build_journey_map(transfer_journeys[0], active_alerts=alerts)._repr_html_()
    assert "Pickup" in j_html
    assert "Transfer" in j_html
    assert "Destination" in j_html


def test_home_route_search_and_navigation(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    at = AppTest.from_file(_app_path(), default_timeout=20).run()
    assert not at.exception
    assert at.session_state["active_page"] == "Home"
    assert any("Build" in element.value for element in at.markdown)

    # Clicking "Find My Route" searches default Tower -> NIPA and navigates to Plan Journey
    find_btn = next(b for b in at.button if "Find My Route" in b.label)
    find_btn.click().run()
    assert not at.exception
    assert at.session_state["active_page"] == "Plan Journey"
    assert at.session_state["has_searched"] is True
    assert at.session_state["last_journeys"]
    assert at.session_state["last_journeys"][0].transfer_count <= 2
    assert all(not leg.is_demo for leg in at.session_state["last_journeys"][0].legs)

    # Return Home and test 1-transfer sample trip card
    next(b for b in at.button if b.label == "Home").click().run()
    assert not at.exception
    assert at.session_state["active_page"] == "Home"

    sample_buttons = [b for b in at.button if b.label == "Explore Route"]
    assert len(sample_buttons) >= 2
    sample_buttons[1].click().run()  # Clifton -> NIPA (1-Transfer)
    assert not at.exception
    assert at.session_state["active_page"] == "Plan Journey"
    assert at.session_state["last_journeys"][0].transfer_count in (0, 1)

    # Test 2-transfer (empty result) case via Plan Journey selectors
    at.selectbox(key="plan_origin_select").select("Sohrab Goth")
    at.selectbox(key="plan_dest_select").select("Korangi")
    next(b for b in at.button if b.label == "Search").click().run()
    assert not at.exception
    assert all(j.transfer_count <= 2 for j in at.session_state["last_journeys"])


def test_ai_alerts_and_transport_admin_pages(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    at = AppTest.from_file(_app_path(), default_timeout=20).run()
    assert not at.exception

    # AI Assistant tab (English + Roman Urdu offline fallback)
    next(b for b in at.button if b.label == "AI Assistant").click().run()
    assert not at.exception
    assert at.session_state["active_page"] == "AI Assistant"

    next(b for b in at.button if "Saddar to NIPA" in b.label).click().run()
    assert not at.exception
    reply = at.session_state["chat_messages"][-1]["content"]
    assert "Saddar" in reply or "NIPA" in reply

    next(b for b in at.button if "Clifton se NIPA" in b.label).click().run()
    assert not at.exception
    ru_reply = at.session_state["chat_messages"][-1]["content"]
    assert "Clifton" in ru_reply or "NIPA" in ru_reply

    # Traffic Alerts tab + expired toggle
    next(b for b in at.button if b.label == "Traffic Alerts").click().run()
    assert not at.exception
    assert at.session_state["active_page"] == "Traffic Alerts"
    expired_cb = next(c for c in at.checkbox if "Show expired" in c.label)
    expired_cb.check().run()
    assert not at.exception

    # Transport Information tab + separate Admin console toggle
    next(b for b in at.button if b.label == "Transport Information").click().run()
    assert not at.exception
    assert at.session_state["active_page"] == "Transport Information"
    assert at.session_state["show_admin_panel"] is False

    next(b for b in at.button if "Open Admin Tools" in b.label).click().run()
    assert not at.exception
    assert at.session_state["show_admin_panel"] is True
    assert any("Download CSV Template" in b.label for b in at.button) or len(at.selectbox) >= 1

    for page_name in (
        "Bus Routes",
        "Areas & Stops",
        "Fare Guide",
        "Saved Buses",
        "About Us",
        "Contact",
    ):
        next(b for b in at.button if b.label == page_name).click().run()
        assert not at.exception
        assert at.session_state["active_page"] == page_name
