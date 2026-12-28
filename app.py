"""Karachi Transit AI — Modern public transportation dashboard (Streamlit UI)."""

from __future__ import annotations

import html
import json
from datetime import datetime, timedelta
from typing import Dict, List

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from streamlit_folium import st_folium

from src.chatbot import (
    build_grounding_context,
    generate_chat_reply,
    verify_gemini_connection,
)
from src.config import (
    ZENODO_DIR,
    VEHICLE_COLORS,
    VEHICLE_LABELS,
    VEHICLE_TYPES,
    get_build_identifier,
    get_gemini_key_fingerprint,
    get_gemini_model,
)
from src.database import (
    add_stop_alias,
    add_or_update_stop_admin,
    add_alert,
    build_csv_template,
    delete_alert,
    delete_route,
    export_routes_csv,
    export_sqlite_backup,
    get_alerts,
    get_all_stops,
    has_real_routes,
    get_stop_aliases_map,
    get_data_quality_report,
    get_data_sources,
    get_stops_catalog,
    get_stop_aliases_df,
    get_verification_history,
    get_database_stats,
    import_routes_dataframe,
    init_db,
    load_routes_flat_df,
    load_routes_summary_df,
    update_route_metadata,
    save_recent_search,
    get_recent_searches,
    add_favourite,
    get_favourites,
    remove_favourite,
    submit_passenger_feedback,
    get_walking_transfers,
    get_route_detail,
    get_public_routes_directory,
    get_public_areas_directory,
    get_area_routes,
    get_public_fare_summary,
    get_passenger_feedback_queue,
    moderate_passenger_feedback,
)
from src.importers import run_all_open_imports
from src.importers import import_zenodo_dataset
from src.map_view import build_journey_map, build_network_map
from src.route_finder import (
    JourneyOption,
    extract_origin_destination,
    find_routes,
)
from src.stop_matcher import extract_and_resolve_trip
from src.styles import KARACHI_CSS

# --- Page Config & Styles ---
st.set_page_config(
    page_title="Karachi Transit AI",
    page_icon="🚌",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.markdown(KARACHI_CSS, unsafe_allow_html=True)

# Ensure SQLite schema and clearly labeled DEMO CSV seed data exist
init_db()
zenodo_files = (
    ZENODO_DIR / "karachi_bus_network_node_data.csv",
    ZENODO_DIR / "karachi_bus_network_edge_list.csv",
)
if all(path.is_file() for path in zenodo_files) and not has_real_routes():
    import_zenodo_dataset()

NAV_PAGES = [
    ("Home", "Home"),
    ("Plan Journey", "Plan Your Journey"),
    ("Bus Routes", "Bus Routes"),
    ("Areas & Stops", "Areas & Stops"),
    ("Fare Guide", "Fare Guide"),
    ("Saved Buses", "Saved Buses"),
    ("Traffic Alerts", "Traffic Alerts"),
    ("AI Assistant", "AI Assistant"),
    ("About Us", "About Us"),
    ("Contact", "Contact"),
    ("Transport Information", "Transport Information"),
]

VEHICLE_DESCRIPTIONS: Dict[str, str] = {
    "BRT": "Green Line and Orange Line rapid transit corridors.",
    "People's Bus": "Sindh Mass Transit Authority red urban bus routes.",
    "Pink Bus": "Dedicated Pink Bus routes.",
    "EV Bus": "Electric bus corridors across Karachi.",
    "Double Decker": "Double Decker urban routes.",
    "Bus": "Major east–west and arterial city corridors.",
    "Minibus": "Neighborhood loops and high-frequency connectors.",
    "Coach": "Longer-distance express links across Karachi.",
    "Chinchi": "Short feeder routes bridging local stops and hubs.",
}


def _init_session_state() -> None:
    """Initialize all UI navigation and feature state safely."""
    defaults = {
        "active_page": "Home",
        "origin_input": "Merewether Tower",
        "dest_input": "NIPA Chowrangi",
        "vehicle_filter": list(VEHICLE_TYPES),
        "selected_journey_idx": 0,
        "last_journeys": [],
        "last_origin": "",
        "last_dest": "",
        "has_searched": False,
        "chat_messages": [
            {
                "role": "assistant",
                "content": (
                    "Assalam-o-Alaikum! Welcome to **Karachi Transit AI**. "
                    "Ask me about routes in **English** or **Roman Urdu** — for example:\n"
                    "- *How do I go from Saddar to NIPA?*\n"
                    "- *Clifton se NIPA Chowrangi kaise jaun?*\n\n"
                    "All built-in sample routes and alerts are **DEMO DATA, NOT VERIFIED**. "
                    "I only explain journeys stored in the database and never invent real bus numbers, fares, or live arrivals."
                ),
            }
        ],
        "pending_chat_prompt": None,
        "chat_language": "Auto",
        "show_admin_panel": False,
        "selected_route_code": "",
        "selected_area_name": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


_init_session_state()

for _param_name in ("route", "area", "page", "origin", "destination"):
    if _param_name in st.query_params:
        _param_value = str(st.query_params.get(_param_name, "")).strip()
        if _param_name == "route" and _param_value:
            st.session_state["selected_route_code"] = _param_value
            st.session_state["active_page"] = "Bus Routes"
        elif _param_name == "area" and _param_value:
            st.session_state["selected_area_name"] = _param_value
            st.session_state["active_page"] = "Areas & Stops"
        elif _param_name == "page" and _param_value in {page_id for page_id, _ in NAV_PAGES}:
            st.session_state["active_page"] = _param_value
        elif _param_name == "origin" and _param_value:
            st.session_state["origin_input"] = _param_value
        elif _param_name == "destination" and _param_value:
            st.session_state["dest_input"] = _param_value
@st.cache_data(ttl=120, show_spinner=False)
def _cached_gemini_health(model_name: str, key_fingerprint: str):
    """Run a real minimal Gemini API request, cached briefly per model + key hash.

    Uses only a non-reversible SHA-256 fingerprint as the cache key — never the API key.
    """
    _ = (model_name, key_fingerprint)
    return verify_gemini_connection()


def _short_gemini_reason(status_code: str) -> str:
    """Concise Home KPI subtitle matching the exact verified status code."""
    return {
        "online": "Verified API connection",
        "missing_key": "Add GEMINI_API_KEY in .env",
        "missing_sdk": "Install google-genai",
        "invalid_key": "Invalid API key in .env",
        "quota": "Quota / rate limit hit",
        "model_not_found": "Check GEMINI_MODEL in .env",
        "network": "Network unreachable",
        "empty_response": "Empty API response",
        "error": "API request failed",
    }.get(status_code, "Offline fallback active")


# Snapshot current database and live-verified AI status for this render pass
routes_df = load_routes_flat_df()
all_stops = get_all_stops()
db_stats = get_database_stats()
active_alerts = get_alerts(include_expired=False)
gemini_ready, gemini_status_code, gemini_status_msg, gemini_model = _cached_gemini_health(
    get_gemini_model(),
    get_gemini_key_fingerprint(),
)

# Keep selected stops valid if an admin imports/deletes routes
if all_stops:
    if st.session_state["origin_input"] not in all_stops:
        st.session_state["origin_input"] = all_stops[0]
    if st.session_state["dest_input"] not in all_stops:
        st.session_state["dest_input"] = all_stops[-1] if len(all_stops) > 1 else all_stops[0]


def _clear_select_widget_keys() -> None:
    """Clear page-scoped selectbox keys so dropdowns always sync with latest origin/dest."""
    for key in (
        "home_origin_select",
        "home_dest_select",
        "plan_origin_select",
        "plan_dest_select",
        "plan_vehicle_filter",
    ):
        st.session_state.pop(key, None)


def _run_route_search(origin: str, destination: str, vehicle_types: List[str]) -> None:
    """Execute the deterministic route finder and cache results in session state."""
    results = find_routes(
        routes_df,
        origin,
        destination,
        vehicle_types=vehicle_types,
        include_demo=False,
        walking_transfers=get_walking_transfers(),
    )
    save_recent_search(origin, destination)
    st.session_state["origin_input"] = origin
    st.session_state["dest_input"] = destination
    st.session_state["last_origin"] = origin
    st.session_state["last_dest"] = destination
    st.session_state["last_journeys"] = results
    st.session_state["selected_journey_idx"] = 0
    st.session_state["has_searched"] = True


def _open_journey_search(origin: str, destination: str, vehicle_types: List[str] | None = None) -> None:
    """Search a route and smoothly navigate the passenger to Plan Journey."""
    chosen_types = vehicle_types if vehicle_types else list(VEHICLE_TYPES)
    st.session_state["vehicle_filter"] = chosen_types
    _run_route_search(origin, destination, chosen_types)
    _clear_select_widget_keys()
    st.session_state["active_page"] = "Plan Journey"
    st.rerun()


def _go_to_page(page_name: str, open_admin: bool = False) -> None:
    """Navigate cleanly between top-level platform views."""
    _clear_select_widget_keys()
    st.session_state["active_page"] = page_name
    if page_name == "Transport Information" and open_admin:
        st.session_state["show_admin_panel"] = True
    st.rerun()


def _render_navbar() -> None:
    """Render a responsive public navigation bar with all passenger-facing sections."""
    current = st.session_state["active_page"]
    with st.container(key="kt_navbar"):
        brand_row = st.columns([1.0])
        with brand_row[0]:
            st.markdown(
                """
                <div class="kt-brand">
                    <div class="kt-brand-mark">KT</div>
                    <div class="kt-brand-text">
                        <div class="kt-brand-name">Karachi Transit AI</div>
                        <div class="kt-brand-tag">Public Mobility Platform</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        for row_start in range(0, len(NAV_PAGES), 5):
            chunk = NAV_PAGES[row_start:row_start + 5]
            nav_cols = st.columns(5)
            for col, (page_id, label) in zip(nav_cols, chunk):
                with col:
                    is_active = current == page_id
                    if st.button(
                        label,
                        key=f"nav_btn_{page_id}",
                        type="primary" if is_active else "secondary",
                        width="stretch",
                    ):
                        if not is_active:
                            _clear_select_widget_keys()
                            st.session_state["active_page"] = page_id
                            st.rerun()


def _render_page_header(title: str, subtitle: str) -> None:
    """Render a consistent navy-and-teal sub-page header."""
    st.markdown(
        f"""
        <div class="kt-page-header">
            <h2>{html.escape(title)}</h2>
            <p>{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_footer() -> None:
    """Render a clean minimal footer with truthful status and admin link."""
    build_identifier = html.escape(get_build_identifier())
    st.markdown(
        f"""
        <div class="kt-footer">
        <span><strong>Karachi Transit AI</strong> · Built with Python, Streamlit, SQLite, Folium &amp; Google Gemini SDK</span>
        <span>Home · Plan Journey · Bus Routes · Areas &amp; Stops · Fare Guide · Saved Buses · Alerts · AI · About · Contact</span>
        <span>No live vehicle tracking or live traffic feed · Demo records are clearly labeled · Build {build_identifier}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _severity_badge_html(severity: str) -> str:
    """Return high-contrast HTML badge for alert severity."""
    cls = {"High": "kt-badge-high", "Medium": "kt-badge-medium", "Low": "kt-badge-low"}.get(
        severity, "kt-badge-medium"
    )
    return f'<span class="kt-badge {cls}">{html.escape(severity)} Severity</span>'


def _render_alert_card_html(alert: Dict[str, object], compact: bool = False) -> str:
    """Build reusable modern alert card HTML with strict Demo vs Verified distinction."""
    is_verified = alert["is_verified"] == 1
    is_expired = bool(alert.get("is_expired", False))
    sev = str(alert.get("severity", "Medium"))

    classes = ["kt-alert-card", "kt-alert-verified" if is_verified else "kt-alert-demo"]
    if sev == "High":
        classes.append("kt-alert-high")
    if is_expired:
        classes.append("kt-alert-expired")

    ver_cls = "kt-badge-verified" if is_verified else "kt-badge-demo"
    expired_html = ' <span class="kt-badge" style="background:#64748B;">EXPIRED</span>' if is_expired else ""
    pub_str = str(alert.get("published_at", "")).replace("T", " ")
    exp_str = str(alert.get("expires_at", "")).replace("T", " ")

    meta_items = [
        f"<span><strong>Location:</strong> {html.escape(str(alert.get('location', '')))}</span>",
        f"<span><strong>Source:</strong> {html.escape(str(alert.get('source', '')))}</span>",
    ]
    if not compact:
        meta_items.append(f"<span><strong>Published:</strong> {html.escape(pub_str)}</span>")
        meta_items.append(f"<span><strong>Expires:</strong> {html.escape(exp_str)}</span>")

    return (
        f'<div class="{" ".join(classes)}">'
        f'<div>'
        f'<span class="kt-badge {ver_cls}">{html.escape(str(alert.get("verification_label", "DEMO ALERT, NOT VERIFIED")))}</span>'
        f'{_severity_badge_html(sev)}{expired_html}'
        f'</div>'
        f'<div class="kt-alert-title">{html.escape(str(alert.get("title", "")))}</div>'
        f'<div class="kt-alert-desc">{html.escape(str(alert.get("description", "")))}</div>'
        f'<div class="kt-alert-meta">{"".join(meta_items)}</div>'
        f'</div>'
    )


def _render_home_page() -> None:
    """Render the premium passenger-first Home landing page."""
    verified_routes = int(db_stats["verified_routes"])
    demo_routes = int(db_stats["demo_routes"])
    verified_alerts = int(db_stats["verified_alerts"])
    demo_alerts = int(db_stats["active_alerts"]) - verified_alerts

    data_chip = (
        f'<span class="kt-hero-verified-tag">● {db_stats["real_routes"]} imported routes · '
        f'{db_stats["source_published_routes"]} source-published</span>'
    )

    st.markdown(
        f"""
        <div class="kt-hero">
            <div class="kt-hero-grid"></div>
            <div class="kt-hero-content">
                <div>
                    <span class="kt-eyebrow">Karachi Public Transit Navigation</span>
                    {data_chip}
                </div>
                <h1>Explore Karachi.<br><span class="kt-hero-accent">Travel Smarter.</span></h1>
                <p>
                    Find direct and one-transfer routes across buses, minibuses, coaches, and Chinchi —
                    paired with interactive OpenStreetMap directions, transparent alerts, and bilingual
                    English &amp; Roman Urdu AI guidance.
                </p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Public homepage search supports stops and route numbers using real database records.
    with st.container(key="kt_public_search"):
        homepage_query = st.text_input(
            "Search area, landmark, bus number or route",
            key="homepage_global_search",
            placeholder="Try NIPA, Gulshan-e-Iqbal, ZEN-11-A",
        )
        if homepage_query.strip():
            q = homepage_query.strip().casefold()
            stop_matches = [
                stop for stop in all_stops
                if q in stop.casefold()
            ][:8]
            route_matches = get_public_routes_directory(query=q)
            if stop_matches:
                st.caption("Area / stop matches")
                s_cols = st.columns(min(4, len(stop_matches)))
                for col, stop in zip(s_cols, stop_matches[:4]):
                    with col:
                        if st.button(stop, key=f"home_search_stop_{stop}", width="stretch"):
                            st.session_state["selected_area_name"] = stop
                            st.session_state["active_page"] = "Areas & Stops"
                            st.rerun()
            if route_matches:
                st.caption("Route matches")
                r_cols = st.columns(min(3, len(route_matches)))
                for col, route in zip(r_cols, route_matches[:3]):
                    with col:
                        if st.button(
                            f"{route['route_code']} · {route['route_name']}",
                            key=f"home_search_route_{route['route_code']}",
                            width="stretch",
                        ):
                            st.session_state["selected_route_code"] = str(route["route_code"])
                            st.session_state["active_page"] = "Bus Routes"
                            st.rerun()
            if not stop_matches and not route_matches:
                st.info("No matching area or route was found. Try a landmark or exact stop name.")

    # Elevated Primary Search Card
    with st.container(key="kt_hero_search"):
        if not all_stops:
            st.warning("No stops are loaded yet. Open Transport Info → Admin to import route CSV files.")
        else:
            c_from, c_swap, c_to, c_btn = st.columns(
                [2.3, 0.45, 2.3, 1.35],
                vertical_alignment="bottom",
            )
            with c_from:
                home_from = st.selectbox(
                    "From (Starting Location)",
                    options=all_stops,
                    index=all_stops.index(st.session_state["origin_input"]),
                    key="home_origin_select",
                )
            with c_swap:
                if st.button("⇄", key="home_swap_btn", help="Swap From and To", width="stretch"):
                    current_to = st.session_state.get("home_dest_select", st.session_state["dest_input"])
                    st.session_state["origin_input"] = current_to
                    st.session_state["dest_input"] = home_from
                    _clear_select_widget_keys()
                    st.rerun()
            with c_to:
                home_to = st.selectbox(
                    "To (Destination)",
                    options=all_stops,
                    index=all_stops.index(st.session_state["dest_input"]),
                    key="home_dest_select",
                )
            with c_btn:
                if st.button("Find My Route →", key="home_find_btn", type="primary", width="stretch"):
                    if home_from == home_to:
                        st.warning("Please choose two different stops.")
                    else:
                        _open_journey_search(home_from, home_to)

            st.caption(
                "Checks direct & 1-transfer connections across all vehicle types. "
                "Estimated fares appear only when verified data is available."
            )

    # Popular Karachi Destinations (Quick Shortcuts)
    st.markdown(
        """
        <div class="kt-section-head">
            <div>
                <div class="kt-section-title">Popular Karachi Destinations</div>
                <div class="kt-section-sub">One-tap shortcuts to jump straight into journey planning</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    real_areas = get_public_areas_directory()
    preferred_area_names = [
        "Saddar",
        "Tower",
        "Numaish",
        "NIPA",
        "Gulshan-e-Iqbal",
        "Sohrab Goth",
        "Korangi",
        "Malir",
        "Gulistan-e-Johar",
        "Nursery",
    ]
    preferred_lookup = {str(area["area_name"]).casefold(): str(area["area_name"]) for area in real_areas}
    popular_names = []
    for preferred in preferred_area_names:
        matched = preferred_lookup.get(preferred.casefold())
        if matched:
            popular_names.append(matched)
    if len(popular_names) < 6:
        popular_names.extend(
            str(area["area_name"])
            for area in real_areas
            if str(area["area_name"]) not in popular_names
        )
    available_popular = [(name, all_stops[0]) for name in popular_names[:9] if name in all_stops or len(get_area_routes(name)) > 0]
    if available_popular:
        with st.container(key="kt_shortcuts"):
            for row_start in range(0, len(available_popular), 3):
                chunk = available_popular[row_start : row_start + 3]
                p_cols = st.columns(3)
                for col, (dest, fallback_orig) in zip(p_cols, chunk):
                    with col:
                        if st.button(f"📍 {dest}", key=f"pop_{dest}", width="stretch"):
                            st.session_state["selected_area_name"] = dest
                            st.session_state["active_page"] = "Areas & Stops"
                            st.rerun()

    supported_categories = [
        (vt, db_stats["by_type"].get(vt, 0))
        for vt in VEHICLE_TYPES
        if db_stats["by_type"].get(vt, 0) > 0
    ]
    if supported_categories:
        st.markdown(
            """
            <div class="kt-section-head">
                <div>
                    <div class="kt-section-title">Explore by Transport Category</div>
                    <div class="kt-section-sub">Only categories represented by real stored routes are shown</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        cat_cols = st.columns(min(4, len(supported_categories)), gap="medium")
        for idx, (vehicle_type, route_count) in enumerate(supported_categories):
            with cat_cols[idx % len(cat_cols)]:
                st.markdown(
                    f"""
                    <div class="kt-stat-card">
                        <div class="kt-stat-label">{html.escape(VEHICLE_LABELS[vehicle_type])}</div>
                        <strong>{route_count}</strong> route{'s' if route_count != 1 else ''}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button(
                    f"View {VEHICLE_LABELS[vehicle_type]}",
                    key=f"home_category_{vehicle_type}",
                    width="stretch",
                ):
                    st.session_state["bus_directory_category"] = vehicle_type
                    st.session_state["active_page"] = "Bus Routes"
                    st.rerun()

    # Source-attributed popular route searches
    sample_trips = [
        ("Popular Search", "Tower → NIPA", "Merewether Tower", "NIPA Chowrangi", "Database search", "#0D9488"),
        ("Popular Search", "Clifton → NIPA", "Clifton", "NIPA Chowrangi", "Database search", "#D97706"),
        ("Popular Search", "Saddar → Malir", "Saddar", "Malir Halt", "Database search", "#0A1628"),
    ]
    valid_samples = [t for t in sample_trips if t[2] in all_stops and t[3] in all_stops]
    if valid_samples:
        s_cols = st.columns(len(valid_samples), gap="medium")
        for col, (tag, title, orig, dest, desc, accent) in zip(s_cols, valid_samples):
            with col:
                st.markdown(
                    f"""
                    <div class="kt-sample-meta" style="border-top: 4px solid {accent};">
                        <span class="kt-badge" style="background:{accent};">{html.escape(tag)}</span>
                        <div style="font-family:'Plus Jakarta Sans',sans-serif;font-weight:800;font-size:1.05rem;color:#0A1628;margin-top:0.35rem;">
                            {html.escape(title)}
                        </div>
                        <div style="font-size:0.82rem;color:#64748B;margin-top:0.15rem;">
                            {html.escape(desc)}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button("Explore Route", key=f"sample_{orig}_{dest}", width="stretch"):
                    _open_journey_search(orig, dest)

    recent = get_recent_searches(limit=4)
    favourites = get_favourites()
    if recent or favourites:
        st.markdown(
            """
            <div class="kt-section-head">
                <div>
                    <div class="kt-section-title">Your Recent &amp; Favourite Journeys</div>
                    <div class="kt-section-sub">Stored locally on this device, without account registration</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        r1, r2 = st.columns(2, gap="medium")
        with r1:
            st.markdown("**Recent searches**")
            if not recent:
                st.caption("No recent searches yet.")
            for item in recent:
                if st.button(
                    f"{item['origin_name']} → {item['destination_name']}",
                    key=f"recent_{item['origin_name']}_{item['destination_name']}",
                    width="stretch",
                ):
                    _open_journey_search(item["origin_name"], item["destination_name"])
        with r2:
            st.markdown("**Saved favourites**")
            if not favourites:
                st.caption("Save a journey from the route planner.")
            for fav in favourites[:4]:
                if fav["favourite_type"] == "journey":
                    if st.button(
                        f"{fav['origin_name']} → {fav['destination_name']}",
                        key=f"fav_{fav['id']}",
                        width="stretch",
                    ):
                        _open_journey_search(fav["origin_name"], fav["destination_name"])

    # Compact Honest Statistics Section (Explicitly distinguishing Demo vs Verified)
    st.markdown(
        """
        <div class="kt-section-head">
            <div>
                <div class="kt-section-title">Network Snapshot</div>
                <div class="kt-section-sub">Transparent breakdown distinguishing verified records from demo placeholders</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    by_type = db_stats["by_type"]
    st1, st2, st3, st4 = st.columns(4, gap="medium")
    stats_items = [
        (
            st1,
            "Stored Routes",
            str(db_stats["total_routes"]),
            f"B:{by_type['Bus']} · M:{by_type['Minibus']} · C:{by_type['Coach']} · CH:{by_type['Chinchi']}",
            f"{verified_routes} verified · {demo_routes} demo",
            "#0D9488",
        ),
        (
            st2,
            "Mapped Stops",
            str(db_stats["unique_stops"]),
            "OpenStreetMap coordinates ready",
            "Approximate Karachi hubs",
            "#0A1628",
        ),
        (
            st3,
            "Active Alerts",
            str(db_stats["active_alerts"]),
            "Manual entry only (no live feed)",
            f"{verified_alerts} verified · {demo_alerts} demo",
            "#F59E0B",
        ),
        (
            st4,
            "AI Travel Assistant",
            "Online" if gemini_ready else "Offline",
            gemini_model if gemini_ready else _short_gemini_reason(gemini_status_code),
            "Live-verified · EN / Roman Urdu" if gemini_ready else "Offline fallback · EN / Roman Urdu",
            "#10B981" if gemini_ready else "#F59E0B",
        ),
    ]
    for col, label, val, meta, split_txt, dot_color in stats_items:
        with col:
            st.markdown(
                f"""
                <div class="kt-stat-card">
                    <div class="kt-stat-top">
                        <span class="kt-stat-label">{html.escape(label)}</span>
                        <span class="kt-stat-dot" style="background:{dot_color};"></span>
                    </div>
                    <div class="kt-stat-value">{html.escape(val)}</div>
                    <div class="kt-stat-meta">{html.escape(meta)}</div>
                    <span class="kt-stat-split">{html.escape(split_txt)}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # Road Alert Preview on Home
    a_head_col, a_btn_col = st.columns([4, 1], vertical_alignment="center")
    with a_head_col:
        st.markdown(
            """
            <div class="kt-section-head" style="margin-bottom:0.4rem;">
                <div>
                    <div class="kt-section-title">Road Alert Preview</div>
                    <div class="kt-section-sub">Manual advisory board — not connected to a live traffic or news feed</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with a_btn_col:
        if st.button("View All Alerts →", key="home_view_alerts", width="stretch"):
            _go_to_page("Traffic Alerts")

    if not active_alerts:
        st.markdown(
            '<div class="kt-notice kt-notice-slate">No active road alerts recorded right now.</div>',
            unsafe_allow_html=True,
        )
    else:
        preview_alerts = active_alerts[:2]
        al_cols = st.columns(len(preview_alerts), gap="medium")
        for col, alert in zip(al_cols, preview_alerts):
            with col:
                st.markdown(_render_alert_card_html(alert, compact=True), unsafe_allow_html=True)

    # Discreet quick-access strip for judges/admins
    st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)
    ft1, ft2, ft3 = st.columns(3, gap="medium")
    with ft1:
        if st.button("💬 Ask the AI Assistant", key="home_go_ai", width="stretch"):
            _go_to_page("AI Assistant")
    with ft2:
        if st.button("🗺 Open Network Map", key="home_go_map", width="stretch"):
            _go_to_page("Plan Journey")
    with ft3:
        if st.button("⚙ Manage Data (Admin)", key="home_go_admin", width="stretch"):
            _go_to_page("Transport Information", open_admin=True)


def _render_journey_card(journey: JourneyOption, idx: int, is_selected: bool) -> None:
    """Render a sleek, modern journey card with timeline leg blocks and verified-only fare."""
    card_classes = ["kt-route-card"]
    if journey.transfer_count > 0:
        card_classes.append("kt-route-card-transfer")
    if is_selected:
        card_classes.append("kt-route-card-selected")

    transfer_badge = (
        '<span class="kt-badge kt-badge-direct">DIRECT</span>'
        if journey.transfer_count == 0
        else f'<span class="kt-badge kt-badge-transfer">{journey.transfer_count} TRANSFER{"S" if journey.transfer_count != 1 else ""}</span>'
    )
    if journey.has_demo_data:
        ver_badge = '<span class="kt-badge kt-badge-demo">DEMO DATA, NOT VERIFIED</span>'
    elif journey.verification_label == "Independently verified":
        ver_badge = '<span class="kt-badge kt-badge-verified">INDEPENDENTLY VERIFIED</span>'
    elif journey.verification_label == "Source-published":
        ver_badge = '<span class="kt-badge kt-badge-transfer">SOURCE-PUBLISHED - NOT INDEPENDENTLY VERIFIED</span>'
    else:
        ver_badge = '<span class="kt-badge kt-badge-demo">UNVERIFIED / NOT CURRENTLY CONFIRMED</span>'
    freshness_badge = (
        f'<div style="font-size:0.72rem;color:#64748B;margin-top:0.35rem;">'
        f'Freshness: {html.escape(journey.freshness_label)}</div>'
    )

    legs_html = []
    for leg_idx, leg in enumerate(journey.legs, start=1):
        v_color = VEHICLE_COLORS.get(leg.vehicle_type, "#0A1628")
        stop_word = "stop" if leg.stops_traveled == 1 else "stops"
        legs_html.append(
            f'<div class="kt-leg-box">'
            f'<div>'
            f'<span class="kt-badge" style="background:{v_color};">{html.escape(leg.vehicle_type)} · {html.escape(leg.route_code)}</span>'
            f'<span style="font-size:0.78rem;color:#475569;font-weight:600;">{html.escape(leg.route_name)}</span>'
            f'</div>'
            f'<div class="kt-leg-stops">{html.escape(leg.boarding_stop)} &rarr; {html.escape(leg.dropoff_stop)}</div>'
            f'<div class="kt-leg-detail">{leg.stops_traveled} {stop_word} · {html.escape(leg.direction)} direction</div>'
            f'</div>'
        )
        if leg_idx == 1 and journey.transfer_stop:
            legs_html.append(
                f'<div class="kt-transfer-divider">⇄ Transfer at {html.escape(journey.transfer_stop)}</div>'
            )

    fare_cls = "kt-fare-verified" if journey.all_fares_verified else "kt-fare-hidden"
    fare_label = journey.fare_display if journey.all_fares_verified else "Fare unavailable (unverified)"
    selected_tag = " · On Map" if is_selected else ""

    st.markdown(
        f"""
        <div class="{' '.join(card_classes)}">
            <div class="kt-route-header">
                <div class="kt-route-title">Option {idx + 1}{html.escape(selected_tag)}</div>
                <div>{transfer_badge}{ver_badge}</div>
            </div>
            {freshness_badge}
            {''.join(legs_html)}
            <div class="kt-fare-row">
                <span style="color:#475569;font-weight:600;">Estimated Fare</span>
                <span class="{fare_cls}">{html.escape(fare_label)}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    b_map, b_ai, b_exp = st.columns([1.05, 1.0, 1.8])
    with b_map:
        if st.button(
            "✓ On Map" if is_selected else "View on Map",
            key=f"select_journey_{idx}",
            width="stretch",
            disabled=is_selected,
        ):
            st.session_state["selected_journey_idx"] = idx
            st.rerun()
    with b_ai:
        if st.button("Ask AI", key=f"ask_ai_journey_{idx}", width="stretch"):
            st.session_state["pending_chat_prompt"] = (
                f"Please explain Option {idx + 1} from {journey.origin} to {journey.destination}."
            )
            st.session_state["selected_journey_idx"] = idx
            st.session_state["active_page"] = "AI Assistant"
            st.rerun()
    with b_exp:
        if st.button("★ Save", key=f"save_journey_{idx}", width="stretch"):
            ok, message = add_favourite(
                favourite_type="journey",
                origin=journey.origin,
                destination=journey.destination,
                route_code=journey.legs[0].route_code,
                label=f"{journey.origin} → {journey.destination}",
            )
            if ok:
                st.toast(message)
            journey_item = {
                "origin": journey.origin,
                "destination": journey.destination,
                "label": f"{journey.origin} → {journey.destination}",
                "savedAt": datetime.now().isoformat(),
            }
            components.html(
                f"""
                <script>
                const key = "kt_saved_journeys";
                let items = [];
                try {{ items = JSON.parse(localStorage.getItem(key) || "[]"); }} catch (e) {{}}
                const item = {json.dumps(journey_item)};
                if (!items.some(x => x.origin === item.origin && x.destination === item.destination)) {{
                  items.unshift(item);
                  localStorage.setItem(key, JSON.stringify(items.slice(0,100)));
                }}
                </script>
                """,
                height=0,
            )
        with st.expander("Stops & Easy Steps"):
            for step in journey.plain_steps:
                st.write(step)
            for leg_i, leg in enumerate(journey.legs, start=1):
                st.caption(f"Leg {leg_i} ({leg.route_code}): " + " → ".join(s.stop_name for s in leg.stops))
                leg_fare = (
                    f"Rs. {float(leg.fare_pkr):,.0f}"
                    if leg.fare_verified and leg.fare_pkr is not None
                    else "Fare not available"
                )
                st.caption(f"Leg fare: {leg_fare}")


def _render_plan_journey_page() -> None:
    """Render the dedicated route results and interactive Folium map page."""
    _render_page_header(
        "Plan Your Journey",
        "Compare direct and one-transfer options alongside an interactive Karachi OpenStreetMap view.",
    )

    if not all_stops:
        st.warning("No stops found in the database. Go to Transport Info → Admin to import route CSV data.")
        return

    # Clean Search & Filter Bar
    with st.container(border=True):
        c_o, c_sw, c_d, c_v, c_pref, c_go = st.columns(
            [1.65, 0.42, 1.65, 1.55, 1.55, 1.05],
            vertical_alignment="bottom",
        )
        with c_o:
            origin = st.selectbox(
                "From",
                options=all_stops,
                index=all_stops.index(st.session_state["origin_input"]),
                key="plan_origin_select",
            )
        with c_sw:
            if st.button("⇄", key="plan_swap_btn", help="Swap locations", width="stretch"):
                st.session_state["origin_input"], st.session_state["dest_input"] = (
                    st.session_state.get("plan_dest_select", st.session_state["dest_input"]),
                    origin,
                )
                st.session_state.pop("plan_origin_select", None)
                st.session_state.pop("plan_dest_select", None)
                st.rerun()
        with c_d:
            destination = st.selectbox(
                "To",
                options=all_stops,
                index=all_stops.index(st.session_state["dest_input"]),
                key="plan_dest_select",
            )
        with c_v:
            selected_types = st.multiselect(
                "Vehicle Types",
                options=VEHICLE_TYPES,
                default=st.session_state["vehicle_filter"],
                key="plan_vehicle_filter",
            )
        with c_pref:
            preference = st.selectbox(
                "Journey Preference",
                ["Best journey", "Fewest stops", "Fewest bus changes", "Lowest estimated fare"],
                key="plan_preference",
            )
            pink_only = st.checkbox("Pink Bus only", value=False, key="plan_pink_only")
        with c_go:
            if st.button("Search", key="plan_search_btn", type="primary", width="stretch"):
                if origin == destination:
                    st.warning("Pick two different stops.")
                elif not selected_types:
                    st.warning("Select at least one vehicle type.")
                else:
                    st.session_state["vehicle_filter"] = list(selected_types)
                    _run_route_search(origin, destination, list(selected_types))
                    journeys = st.session_state["last_journeys"]
                    if pink_only:
                        journeys = [
                            journey for journey in journeys
                            if all(leg.vehicle_type == "Pink Bus" for leg in journey.legs)
                        ]
                    if preference == "Fewest stops":
                        journeys.sort(key=lambda journey: journey.total_hops)
                    elif preference == "Fewest bus changes":
                        journeys.sort(key=lambda journey: (journey.transfer_count, journey.total_hops))
                    elif preference == "Lowest estimated fare":
                        journeys.sort(
                            key=lambda journey: (
                                0 if journey.total_verified_fare_pkr is not None else 1,
                                journey.total_verified_fare_pkr
                                if journey.total_verified_fare_pkr is not None
                                else float("inf"),
                                journey.transfer_count,
                            )
                        )
                    st.session_state["last_journeys"] = journeys
                    st.rerun()
            if st.button("Clear", key="plan_clear_btn", width="stretch"):
                st.session_state["has_searched"] = False
                st.session_state["last_journeys"] = []
                st.session_state["last_origin"] = ""
                st.session_state["last_dest"] = ""
                st.rerun()

    left_col, right_col = st.columns([1.03, 1.17], gap="large")
    journeys: List[JourneyOption] = st.session_state["last_journeys"]

    with left_col:
        if not st.session_state["has_searched"]:
            st.markdown(
                """
                <div class="kt-empty-card">
                    <div style="font-size:1.75rem;">🧭</div>
                    <h4>Ready when you are</h4>
                    <p>Choose your pickup and destination above to see direct and one-transfer routes, or try a popular Karachi trip below.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
            q1, q2 = st.columns(2)
            with q1:
                if "Merewether Tower" in all_stops and "NIPA Chowrangi" in all_stops:
                    if st.button("Direct: Tower → NIPA", key="pj_q1", width="stretch"):
                        _open_journey_search("Merewether Tower", "NIPA Chowrangi")
            with q2:
                if "Clifton" in all_stops and "NIPA Chowrangi" in all_stops:
                    if st.button("1-Transfer: Clifton → NIPA", key="pj_q2", width="stretch"):
                        _open_journey_search("Clifton", "NIPA Chowrangi")
        elif not journeys:
            st.markdown(
                f"""
                <div class="kt-empty-card">
                    <div style="font-size:1.75rem;">🔎</div>
                    <h4>No direct or 1-transfer route found</h4>
                    <p>
                        We could not connect <strong>{html.escape(st.session_state['last_origin'])}</strong>
                        to <strong>{html.escape(st.session_state['last_dest'])}</strong> within 1 transfer
                        using the current vehicle filter and database.
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.caption("Some pairs require 2+ transfers or haven't been imported into the database yet.")
        else:
            st.markdown(
                f"**{html.escape(st.session_state['last_origin'])} → {html.escape(st.session_state['last_dest'])}**"
                f" &nbsp;·&nbsp; {len(journeys)} option{'s' if len(journeys) != 1 else ''}"
            )
            if any(j.has_demo_data for j in journeys):
                st.markdown(
                    '<div class="kt-notice kt-notice-amber">'
                    '<span><strong>Demo Data Notice:</strong> Illustrative routes shown below are NOT verified. Do not rely on them for real travel.</span>'
                    '</div>',
                    unsafe_allow_html=True,
                )

            selected_idx = min(st.session_state["selected_journey_idx"], len(journeys) - 1)
            for idx, journey in enumerate(journeys):
                _render_journey_card(journey, idx, is_selected=(idx == selected_idx))

    with right_col:
        legend_html = "".join(
            f'<span><span class="kt-legend-dot" style="background:{color};"></span>{html.escape(vt)}</span>'
            for vt, color in VEHICLE_COLORS.items()
        )
        map_title = (
            f"Journey Map · Option {min(st.session_state['selected_journey_idx'], len(journeys) - 1) + 1}"
            if st.session_state["has_searched"] and journeys
            else "Karachi Network Overview"
        )
        st.markdown(
            f"""
            <div class="kt-map-header">
                <span class="kt-map-title">{html.escape(map_title)}</span>
                <div class="kt-legend-row">{legend_html}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.session_state["has_searched"] and journeys:
            selected_idx = min(st.session_state["selected_journey_idx"], len(journeys) - 1)
            fmap = build_journey_map(journeys[selected_idx], active_alerts=active_alerts)
        else:
            fmap = build_network_map(routes_df, vehicle_types=st.session_state["vehicle_filter"])

        st_folium(fmap, height=540, width=None, returned_objects=[])
        st.caption("🟢 Pickup · 🟠 Transfer · 🔴 Drop-off · Dashed line = Leg 2 · Map tiles: OpenStreetMap")


def _handle_chat_message(user_text: str) -> None:
    """Ground a natural-language question in real route finder results and reply safely."""
    st.session_state["chat_messages"].append({"role": "user", "content": user_text})

    stop_catalog = get_stops_catalog(include_demo=True)
    stop_aliases = get_stop_aliases_map()
    origin_resolution, dest_resolution = extract_and_resolve_trip(
        user_text,
        stop_catalog,
        aliases_map=stop_aliases,
    )
    matched_origin = (
        origin_resolution.matched_stop.stop_name
        if origin_resolution and origin_resolution.status == "resolved" and origin_resolution.matched_stop
        else None
    )
    matched_dest = (
        dest_resolution.matched_stop.stop_name
        if dest_resolution and dest_resolution.status == "resolved" and dest_resolution.matched_stop
        else None
    )
    matched_journeys: List[JourneyOption] = []

    if matched_origin and matched_dest:
        matched_journeys = find_routes(
            routes_df,
            matched_origin,
            matched_dest,
            include_demo=False,
            walking_transfers=get_walking_transfers(),
        )
    elif (
        not matched_origin
        and st.session_state["has_searched"]
        and st.session_state["last_origin"]
        and st.session_state["last_dest"]
    ):
        matched_origin = st.session_state["last_origin"]
        matched_dest = st.session_state["last_dest"]
        matched_journeys = st.session_state["last_journeys"]

    grounding = build_grounding_context(
        known_stops=all_stops,
        matched_origin=matched_origin,
        matched_dest=matched_dest,
        journeys=matched_journeys,
        active_alerts=active_alerts,
        vehicle_counts=db_stats["by_type"],
        origin_resolution=origin_resolution,
        dest_resolution=dest_resolution,
    )

    reply, _ = generate_chat_reply(
        user_message=user_text,
        chat_history=st.session_state["chat_messages"][:-1],
        language_pref=st.session_state["chat_language"],
        grounding_context=grounding,
        matched_origin=matched_origin,
        matched_dest=matched_dest,
        journeys=matched_journeys,
        active_alerts=active_alerts,
    )
    st.session_state["chat_messages"].append({"role": "assistant", "content": reply})


def _render_ai_assistant_page() -> None:
    """Render the dedicated modern AI Assistant chat page."""
    _render_page_header(
        "AI Travel Assistant",
        "Ask about routes, transfers, and active advisories in English or Roman Urdu — strictly grounded in your database.",
    )

    _, center, _ = st.columns([0.06, 0.88, 0.06])
    with center:
        # Status & Language Control Strip
        s_col, l_col, r_col, c_col = st.columns([2.35, 1.05, 0.85, 0.75], vertical_alignment="center")
        with s_col:
            if gemini_ready:
                st.markdown(
                    f'<div class="kt-notice kt-notice-teal" style="margin-bottom:0;">'
                    f'<span><strong>● Gemini AI Online</strong> &nbsp;·&nbsp; Verified model: <code>{html.escape(gemini_model)}</code></span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'<div class="kt-notice kt-notice-amber" style="margin-bottom:0;">'
                    f'<span><strong>○ Gemini AI Offline</strong> — {html.escape(gemini_status_msg.replace("`", ""))}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
        with l_col:
            st.selectbox(
                "Language",
                options=["Auto", "English", "Roman Urdu"],
                key="chat_language",
                label_visibility="collapsed",
            )
        with r_col:
            if st.button("Re-test", key="ai_retest_btn", help="Run a fresh live check against Gemini API", width="stretch"):
                _cached_gemini_health.clear()
                st.rerun()
        with c_col:
            if st.button("Clear", key="ai_clear_btn", width="stretch"):
                st.session_state["chat_messages"] = st.session_state["chat_messages"][:1]
                st.rerun()

        if not gemini_ready and gemini_status_code == "missing_key":
            with st.expander("How to connect Google Gemini API (3 quick steps)"):
                st.markdown(
                    "1. Copy `.env.example` to `.env` in the project folder.\n"
                    "2. Paste your Google AI Studio key into `GEMINI_API_KEY=`.\n"
                    "3. Click **Re-test** above (or restart `streamlit run app.py`).\n\n"
                    "Your key is loaded privately from `.env` and never exposed."
                )

        # Quick prompt pills
        st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
        with st.container(key="kt_prompt_chips"):
            prompts = [
                "How do I go from Saddar to NIPA?",
                "Clifton se NIPA Chowrangi kaise jaun?",
                "Are fares verified for these routes?",
                "What road alerts are active?",
            ]
            p_cols = st.columns(4)
            for col, q_text in zip(p_cols, prompts):
                with col:
                    if st.button(q_text, key=f"prompt_{q_text}", width="stretch"):
                        st.session_state["pending_chat_prompt"] = q_text
                        st.rerun()

        # Chat transcript
        st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
        for msg in st.session_state["chat_messages"]:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        pending = st.session_state.get("pending_chat_prompt")
        if pending:
            st.session_state["pending_chat_prompt"] = None
            with st.spinner("Checking database routes and preparing reply..."):
                _handle_chat_message(pending)
            st.rerun()

        user_input = st.chat_input("Ask in English or Roman Urdu (e.g., Tower se Clifton kaise jaun?)")
        if user_input:
            with st.spinner("Checking database routes and preparing reply..."):
                _handle_chat_message(user_input)
            st.rerun()


def _render_traffic_alerts_page() -> None:
    """Render modern road & traffic advisories with Demo vs Verified clarity."""
    _render_page_header(
        "Traffic & Road Alerts",
        "Verified advisories and illustrative demo notices with explicit sources and expiry timestamps.",
    )

    st.markdown(
        '<div class="kt-notice kt-notice-slate">'
        '<span><strong>Source Transparency:</strong> No live traffic, police, or news feed is connected. '
        'Demo notices are illustrative only; verified alerts must be added manually with a real source.</span>'
        '</div>',
        unsafe_allow_html=True,
    )

    f1, f2, f3 = st.columns([1.2, 1.2, 1.3], vertical_alignment="center")
    with f1:
        show_expired = st.checkbox("Show expired alerts", value=False, key="alerts_show_expired")
    with f2:
        verified_only = st.checkbox("Verified alerts only", value=False, key="alerts_verified_only")
    with f3:
        sev_filter = st.selectbox(
            "Severity filter",
            options=["All Severities", "High", "Medium", "Low"],
            key="alerts_sev_filter",
            label_visibility="collapsed",
        )

    alerts = get_alerts(include_expired=show_expired, verified_only=verified_only)
    if sev_filter != "All Severities":
        alerts = [a for a in alerts if str(a.get("severity")) == sev_filter]

    if not alerts:
        st.markdown(
            """
            <div class="kt-empty-card">
                <div style="font-size:1.6rem;">🛣</div>
                <h4>No matching alerts</h4>
                <p>Try adjusting the filters above or add a verified alert manually below.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        for alert in alerts:
            card_col, act_col = st.columns([6, 0.85], vertical_alignment="center")
            with card_col:
                st.markdown(_render_alert_card_html(alert, compact=False), unsafe_allow_html=True)
            with act_col:
                if st.button("Delete", key=f"del_alert_{alert['id']}", width="stretch"):
                    ok, msg = delete_alert(int(alert["id"]))
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
    with st.expander("➕ Manually Add Verified (or Demo) Alert", expanded=False):
        with st.form("add_alert_form", clear_on_submit=True):
            a_title = st.text_input("Alert Title", placeholder="e.g., Lane closure near Numaish")
            a_desc = st.text_area("Incident Description", placeholder="Briefly explain the road impact.")
            c1, c2 = st.columns(2)
            with c1:
                a_location = st.text_input("Location / Stop", placeholder="e.g., Numaish Chowrangi")
                a_source = st.text_input("Source (required for verified)", placeholder="e.g., Karachi Traffic Police notice")
            with c2:
                a_severity = st.selectbox("Severity", options=["Low", "Medium", "High"], index=1)
                a_type = st.radio(
                    "Classification",
                    options=["Verified Alert", "Demo Alert (Not Verified)"],
                    horizontal=True,
                )

            d1, d2 = st.columns(2)
            default_pub = datetime.now().replace(microsecond=0)
            default_exp = default_pub + timedelta(hours=12)
            with d1:
                pub_date = st.date_input("Published Date", value=default_pub.date())
                pub_time = st.time_input("Published Time", value=default_pub.time())
            with d2:
                exp_date = st.date_input("Expiry Date", value=default_exp.date())
                exp_time = st.time_input("Expiry Time", value=default_exp.time())

            if st.form_submit_button("Save Alert", type="primary"):
                ok, msg = add_alert(
                    title=a_title,
                    description=a_desc,
                    location=a_location,
                    source=a_source,
                    published_at=datetime.combine(pub_date, pub_time).isoformat(),
                    expires_at=datetime.combine(exp_date, exp_time).isoformat(),
                    severity=a_severity,
                    is_verified=(a_type == "Verified Alert"),
                    is_demo=(a_type != "Verified Alert"),
                )
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)


def _render_admin_database_section() -> None:
    """Render the isolated Admin / Data Management tools (CSV imports, edits, exports)."""
    st.markdown(
        """
        <div class="kt-admin-banner">
            <strong style="font-size:1rem;">⚙ Admin &amp; Data Management Console</strong><br>
            <span style="font-size:0.84rem;color:#CBD5E1;">
                Separated from the passenger view so normal riders aren't overwhelmed.
                Import verified CSV datasets, export vehicle files, or update/delete stored routes below.
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    quality = get_data_quality_report()
    q1, q2, q3, q4 = st.columns(4)
    q1.metric("Total routes", quality["total_routes_all"], f"{quality['real_routes']} real")
    q2.metric("Total stops", quality["total_stops"], f"{quality['stops_with_coords']} geocoded")
    q3.metric("Missing stop coordinates", quality["stops_missing_coords"])
    q4.metric("Records needing review", quality["records_needing_review"])

    with st.expander("Data quality details"):
        st.write(
            {
                "routes_with_missing_stops": len(quality["routes_missing_stops"]),
                "routes_with_missing_coordinates": len(quality["routes_with_missing_coords"]),
                "duplicate_stop_names": len(quality["duplicate_stop_names"]),
                "verified_fares": quality["verified_fares"],
                "aliases": quality["alias_count"],
                "verified_walking_transfers": quality["walking_transfer_count"],
            }
        )
        if quality["missing_coords_stops"]:
            st.dataframe(pd.DataFrame(quality["missing_coords_stops"]), width="stretch", hide_index=True)
        if quality["routes_missing_stops"]:
            st.dataframe(pd.DataFrame(quality["routes_missing_stops"]), width="stretch", hide_index=True)
        if quality["duplicate_stop_names"]:
            st.dataframe(pd.DataFrame(quality["duplicate_stop_names"]), width="stretch", hide_index=True)

    with st.expander("Open source imports"):
        st.caption("Runs the idempotent Zenodo and SMTA importers already downloaded in data/raw.")
        if st.button("Import Open Zenodo + SMTA Data", key="admin_open_import"):
            report = run_all_open_imports()
            st.json(report)
            st.rerun()

    with st.expander("Backup and provenance"):
        if st.button("Export SQLite backup", key="admin_export_backup"):
            ok, message, path = export_sqlite_backup()
            if ok:
                st.success(message)
            else:
                st.error(message)
        sources = get_data_sources()
        if not sources.empty:
            st.dataframe(sources, width="stretch", hide_index=True)
        history = get_verification_history(limit=30)
        if not history.empty:
            st.dataframe(history, width="stretch", hide_index=True)

    exp_cols = st.columns(4)
    for col, vt in zip(exp_cols, VEHICLE_TYPES):
        with col:
            st.download_button(
                label=f"Export {VEHICLE_LABELS[vt]} CSV",
                data=export_routes_csv(vehicle_type=vt),
                file_name=f"{vt.lower()}_routes.csv",
                mime="text/csv",
                key=f"export_{vt}",
                width="stretch",
            )

    st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)
    imp_col, edit_col = st.columns([1.05, 1.05], gap="large")

    with imp_col:
        with st.container(border=True):
            st.markdown("##### 📥 Import or Update Routes via CSV")
            st.download_button(
                label="Download CSV Template",
                data=build_csv_template(),
                file_name="karachi_transit_template.csv",
                mime="text/csv",
                key="dl_csv_template",
            )
            uploaded_file = st.file_uploader("Upload route CSV file", type=["csv"], key="admin_csv_upload")
            default_vt = st.selectbox(
                "Default vehicle type (if CSV omits `vehicle_type`)",
                options=["Use CSV column"] + VEHICLE_TYPES,
                key="admin_default_vt",
            )
            import_mode = st.radio(
                "Mark imported routes as:",
                options=["Respect CSV column", "DEMO DATA, NOT VERIFIED", "Verified (User Source)"],
                key="admin_import_mode",
            )
            override_source = st.text_input(
                "Source note (optional override)",
                placeholder="e.g., Official transport notice 2026",
                key="admin_override_source",
            )
            replace_existing = st.checkbox(
                "Update/replace existing routes with the same `route_code`",
                value=True,
                key="admin_replace_existing",
            )

            if uploaded_file is not None and st.button("Import CSV into Database", type="primary", key="admin_import_btn"):
                try:
                    upload_df = pd.read_csv(uploaded_file)
                except Exception as exc:
                    st.error(f"Could not read CSV file: {exc}")
                else:
                    override_demo = None
                    if import_mode == "DEMO DATA, NOT VERIFIED":
                        override_demo = True
                    elif import_mode == "Verified (User Source)":
                        override_demo = False

                    ok, msg, _ = import_routes_dataframe(
                        upload_df,
                        default_vehicle_type=None if default_vt == "Use CSV column" else default_vt,
                        override_is_demo=override_demo,
                        override_source=override_source if override_source.strip() else None,
                        replace_existing=replace_existing,
                    )
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(f"Import failed: {msg}")

    with edit_col:
        with st.container(border=True):
            st.markdown("##### ✏️ Update Existing Route Details")
            all_summary = load_routes_summary_df()
            if all_summary.empty:
                st.info("No routes available to edit.")
            else:
                code_options = all_summary["route_code"].tolist()
                selected_code = st.selectbox("Select Route", options=code_options, key="admin_edit_code")
                row = all_summary[all_summary["route_code"] == selected_code].iloc[0]

                with st.form(f"edit_route_{selected_code}"):
                    new_name = st.text_input("Route Name", value=str(row["route_name"]))
                    new_bidir = st.checkbox("Runs in both directions", value=bool(int(row["bidirectional"])))
                    current_fare = None if pd.isna(row["fare_pkr"]) else float(row["fare_pkr"])
                    new_fare_str = st.text_input(
                        "Fare in PKR (leave blank if unknown)",
                        value="" if current_fare is None else str(int(current_fare) if current_fare.is_integer() else current_fare),
                    )
                    new_is_demo = st.checkbox("DEMO DATA, NOT VERIFIED", value=bool(int(row["is_demo"])))
                    new_fare_verified = st.checkbox(
                        "Fare is verified from a reliable source",
                        value=bool(int(row["fare_verified"])),
                    )
                    new_fare_note = st.text_input("Fare Note", value=str(row["fare_note"] or ""))
                    new_source = st.text_input("Source Name", value=str(row["source_name"] or ""))
                    new_status = st.text_input("Verification Status Label", value=str(row["verification_status"]))

                    if st.form_submit_button("Save Route Update", type="primary"):
                        parsed_fare = None
                        if new_fare_str.strip():
                            try:
                                parsed_fare = float(new_fare_str.strip())
                            except ValueError:
                                st.error("Fare must be a valid number (or left blank).")
                                parsed_fare = -1.0
                        if parsed_fare != -1.0:
                            ok, msg = update_route_metadata(
                                route_code=selected_code,
                                route_name=new_name,
                                bidirectional=new_bidir,
                                fare_pkr=parsed_fare,
                                fare_verified=new_fare_verified,
                                fare_note=new_fare_note,
                                is_demo=new_is_demo,
                                verification_status=new_status,
                                source_name=new_source,
                            )
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

                with st.expander("Delete this route"):
                    st.warning(f"This removes **{selected_code}** and all of its stops from SQLite.")
                    if st.button(f"Confirm Delete {selected_code}", key=f"confirm_del_{selected_code}"):
                        ok, msg = delete_route(selected_code)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

    stop_catalog = get_stops_catalog()
    with st.expander("Correction reports moderation queue"):
        queue = get_passenger_feedback_queue(include_resolved=False)
        if not queue:
            st.caption("No open passenger correction reports.")
        for report in queue:
            with st.container(border=True):
                st.markdown(
                    f"**{html.escape(str(report['feedback_type']))}** — "
                    f"{html.escape(str(report['route_code'] or 'No route specified'))}"
                )
                st.caption(
                    f"Stop: {report['stop_name'] or 'Not specified'} · "
                    f"Submitted: {report['created_at']}"
                )
                if report.get("current_information"):
                    st.write("Current: " + str(report["current_information"]))
                if report.get("suggested_correction"):
                    st.write("Suggested: " + str(report["suggested_correction"]))
                if report.get("evidence_url"):
                    st.write("Evidence: " + str(report["evidence_url"]))
                admin_note = st.text_input(
                    "Admin note",
                    key=f"correction_note_{report['id']}",
                )
                a, r = st.columns(2)
                with a:
                    if st.button("Approve", key=f"approve_corr_{report['id']}", width="stretch"):
                        ok, message = moderate_passenger_feedback(
                            int(report["id"]),
                            "Approved",
                            admin_note,
                        )
                        if ok:
                            st.success(message)
                            st.rerun()
                with r:
                    if st.button("Reject", key=f"reject_corr_{report['id']}", width="stretch"):
                        ok, message = moderate_passenger_feedback(
                            int(report["id"]),
                            "Rejected",
                            admin_note,
                        )
                        if ok:
                            st.success(message)
                            st.rerun()

    with st.expander("Add or edit stops and aliases"):
        stop_options = ["Add new stop"] + [f"{row['id']} — {row['canonical_name']}" for row in stop_catalog]
        selected_stop = st.selectbox("Stop", options=stop_options, key="admin_stop_select")
        selected_id = None
        current = None
        if selected_stop != "Add new stop":
            selected_id = int(str(selected_stop).split(" — ", 1)[0])
            current = next((row for row in stop_catalog if int(row["id"]) == selected_id), None)

        stop_name = st.text_input("Canonical stop name", value=str(current["canonical_name"]) if current else "")
        area_name = st.text_input("Area / locality", value=str(current["area_name"] or "") if current else "")
        current_lat = current["latitude"] if current else None
        current_lon = current["longitude"] if current else None
        lat_text = st.text_input("Latitude (leave blank if unknown)", value="" if current_lat is None else str(current_lat))
        lon_text = st.text_input("Longitude (leave blank if unknown)", value="" if current_lon is None else str(current_lon))
        verification_status = st.text_input(
            "Verification status",
            value=str(current["verification_status"] or "Unverified") if current else "Unverified",
        )
        stop_notes = st.text_area("Evidence / notes", value=str(current["notes"] or "") if current else "")

        if st.button("Save stop", key="admin_save_stop"):
            try:
                latitude = float(lat_text.strip()) if lat_text.strip() else None
                longitude = float(lon_text.strip()) if lon_text.strip() else None
            except ValueError:
                st.error("Latitude and longitude must be valid numbers or blank.")
            else:
                ok, message = add_or_update_stop_admin(
                    canonical_name=stop_name,
                    area_name=area_name,
                    latitude=latitude,
                    longitude=longitude,
                    verification_status=verification_status,
                    notes=stop_notes,
                    stop_id=selected_id,
                )
                if ok:
                    st.success(message)
                    st.rerun()
                else:
                    st.error(message)

        if selected_id is not None:
            alias_text = st.text_input("Alternative name / Roman Urdu / Urdu alias", key="admin_stop_alias")
            alias_language = st.selectbox("Alias language", ["en", "roman_ur", "ur"], key="admin_alias_language")
            if st.button("Add alias", key="admin_add_alias"):
                ok, message = add_stop_alias(
                    stop_id=selected_id,
                    alias_text=alias_text,
                    language=alias_language,
                    source="admin",
                )
                if ok:
                    st.success(message)
                    st.rerun()
                else:
                    st.error(message)

        aliases_df = get_stop_aliases_df()
        if not aliases_df.empty:
            st.dataframe(aliases_df, width="stretch", hide_index=True)

    with st.expander("Inspect all raw stops & GPS coordinates"):
        st.dataframe(routes_df, width="stretch", hide_index=True)


def _render_transport_info_page() -> None:
    """Render passenger-friendly transport guide + isolated Admin/Data Management toggle."""
    _render_page_header(
        "Transport Information",
        "Overview of Karachi's transit modes, corridor directory, and our verified-data policy.",
    )

    with st.container(border=True):
        directory_query = st.text_input(
            "Search routes, route numbers, areas or stops",
            placeholder="Example: R1, Gulshan, NIPA Chowrangi",
            key="directory_search",
        )
        if directory_query.strip():
            query = directory_query.strip().lower()
            search_summary = load_routes_summary_df(include_demo=False)
            if not search_summary.empty:
                mask = (
                    search_summary["route_code"].fillna("").str.lower().str.contains(query, regex=False)
                    | search_summary["route_name"].fillna("").str.lower().str.contains(query, regex=False)
                    | search_summary["start_stop"].fillna("").str.lower().str.contains(query, regex=False)
                    | search_summary["end_stop"].fillna("").str.lower().str.contains(query, regex=False)
                )
                matches = search_summary[mask]
                if matches.empty:
                    st.info("No source records match that route or area.")
                else:
                    st.dataframe(
                        matches[
                            ["route_code", "route_name", "vehicle_type", "start_stop", "end_stop", "stop_count", "source_name"]
                        ].rename(
                            columns={
                                "route_code": "Route",
                                "route_name": "Name",
                                "vehicle_type": "Vehicle",
                                "start_stop": "From",
                                "end_stop": "To",
                                "stop_count": "Stops",
                                "source_name": "Source",
                            }
                        ),
                        width="stretch",
                        hide_index=True,
                    )

    # 4 Clean Vehicle Overview Cards
    v_cols = st.columns(4, gap="medium")
    for col, vt in zip(v_cols, VEHICLE_TYPES):
        color = VEHICLE_COLORS[vt]
        count = db_stats["by_type"][vt]
        with col:
            st.markdown(
                f"""
                <div class="kt-vehicle-card">
                    <div class="kt-vehicle-stripe" style="background:{color};"></div>
                    <div class="kt-vehicle-name">{html.escape(VEHICLE_LABELS[vt])}</div>
                    <div class="kt-vehicle-count"><strong>{count}</strong> stored route{'s' if count != 1 else ''}</div>
                    <p style="font-size:0.82rem;color:#64748B;margin:0.45rem 0 0 0;">
                        {html.escape(VEHICLE_DESCRIPTIONS[vt])}
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # Clean Read-Only Corridor Browser (Passenger-friendly!)
    st.markdown(
        """
        <div class="kt-section-head">
            <div>
                <div class="kt-section-title">Corridor Directory</div>
                <div class="kt-section-sub">Browse stored corridors by vehicle type — demo records are explicitly tagged</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    vehicle_tabs = st.tabs([VEHICLE_LABELS[vt] for vt in VEHICLE_TYPES])
    for vtab, vt in zip(vehicle_tabs, VEHICLE_TYPES):
        with vtab:
            summary = load_routes_summary_df(vehicle_type=vt)
            if summary.empty:
                st.info(f"No {vt} routes stored yet.")
            else:
                clean_view = summary[
                    ["route_code", "route_name", "stop_count", "verification_status", "source_name"]
                ].rename(
                    columns={
                        "route_code": "Code",
                        "route_name": "Route Name",
                        "stop_count": "Stops",
                        "verification_status": "Verification Status",
                        "source_name": "Source",
                    }
                )
                st.dataframe(clean_view, width="stretch", hide_index=True)

    # Simple Honesty Cards
    p1, p2, p3 = st.columns(3, gap="medium")
    with p1:
        st.markdown(
            """
            <div class="kt-stat-card">
                <div class="kt-stat-label">No Invented Routes</div>
                <p style="font-size:0.85rem;color:#475569;margin:0.45rem 0 0 0;">
                    Real Karachi route numbers are never guessed. Built-in samples are fictional corridors clearly marked <strong>DEMO DATA, NOT VERIFIED</strong>.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with p2:
        st.markdown(
            """
            <div class="kt-stat-card">
                <div class="kt-stat-label">Verified-Only Fares</div>
                <p style="font-size:0.85rem;color:#475569;margin:0.45rem 0 0 0;">
                    Numeric PKR fares appear only when marked verified on a non-demo route. Unverified fares stay safely hidden.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with p3:
        st.markdown(
            """
            <div class="kt-stat-card">
                <div class="kt-stat-label">No Fake Live Feeds</div>
                <p style="font-size:0.85rem;color:#475569;margin:0.45rem 0 0 0;">
                    This MVP does not display simulated GPS buses or fabricated traffic jams. Alerts require manual entry with a source.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown(
        """
        <div class="kt-section-head">
            <div>
                <div class="kt-section-title">Areas Directory</div>
                <div class="kt-section-sub">Browse major localities represented in the current route database</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    area_names = sorted(
        {
            str(row.get("area_name") or "").strip()
            for row in get_stops_catalog(include_demo=False)
            if str(row.get("area_name") or "").strip()
        }
    )
    if area_names:
        area_cols = st.columns(4)
        for idx, area in enumerate(area_names[:20]):
            with area_cols[idx % 4]:
                st.caption(area)
    else:
        st.caption("Area metadata is limited in the currently imported datasets.")

    with st.expander("Report incorrect information or suggest a stop"):
        feedback_type = st.selectbox(
            "Feedback type",
            ["Report incorrect route", "Suggest missing stop", "Suggest route correction", "General feedback"],
            key="passenger_feedback_type",
        )
        feedback_stop = st.text_input("Related stop (optional)", key="passenger_feedback_stop")
        feedback_text = st.text_area("Details", key="passenger_feedback_text")
        if st.button("Submit for review", key="passenger_feedback_submit"):
            ok, message = submit_passenger_feedback(
                feedback_type=feedback_type,
                stop_name=feedback_stop,
                message=feedback_text,
            )
            if ok:
                st.success(message)
            else:
                st.error(message)

    # Isolated Admin / Data Management Gate
    st.divider()
    ad_text, ad_btn = st.columns([3.5, 1.35], vertical_alignment="center")
    with ad_text:
        st.markdown("**Admin / Data Management** · Import CSVs, export datasets, or update route fares and verification status.")
    with ad_btn:
        is_open = st.session_state["show_admin_panel"]
        if st.button(
            "Hide Admin Tools" if is_open else "Open Admin Tools",
            key="toggle_admin_btn",
            type="secondary" if is_open else "primary",
            width="stretch",
        ):
            st.session_state["show_admin_panel"] = not is_open
            st.rerun()

    if st.session_state["show_admin_panel"]:
        _render_admin_database_section()


def _render_bus_routes_page() -> None:
    """Passenger route directory and individual route detail view."""
    if st.session_state.get("selected_route_code"):
        route_code = str(st.session_state["selected_route_code"])
        detail = get_route_detail(route_code)
        if detail:
            if st.button("← Back to Bus Routes", key="route_detail_back"):
                st.session_state["selected_route_code"] = ""
                st.query_params.pop("route", None)
                st.rerun()
            _render_page_header(
                f"{detail['route_code']} · {detail['route_name']}",
                f"{detail['vehicle_type']} route details based on stored database records.",
            )
            c1, c2, c3 = st.columns(3)
            stops = detail["stops"]
            with c1:
                st.metric("Recorded Stops", len(stops))
            with c2:
                st.metric("Fare", "Verified" if detail["fare_verified"] else "Not available")
            with c3:
                st.metric("Verification", str(detail["data_category"]))

            terminal_start = stops[0]["stop_name"] if stops else "Not available"
            terminal_end = stops[-1]["stop_name"] if stops else "Not available"
            m1, m2 = st.columns(2)
            with m1:
                st.markdown(f"**Start:** {html.escape(terminal_start)}")
            with m2:
                st.markdown(f"**End:** {html.escape(terminal_end)}")

            st.markdown("### Ordered stop sequence")
            for stop in stops:
                coord_note = "Coordinates available" if stop["latitude"] is not None and stop["longitude"] is not None else "Coordinates missing"
                st.markdown(
                    f"{int(stop['stop_order'])}. **{html.escape(str(stop['stop_name']))}** "
                    f"— {html.escape(str(stop['area_name'] or 'Area not specified'))} "
                    f"<span style='color:#64748B;'>({coord_note})</span>",
                    unsafe_allow_html=True,
                )

            source_name = str(detail.get("source_name_full") or detail.get("source_name") or "Source not recorded")
            source_url = str(detail.get("source_url_full") or detail.get("source_url") or "")
            st.markdown("### Data provenance")
            st.caption(f"Source: {source_name}")
            if source_url:
                st.caption(f"Source URL: {source_url}")
            st.caption(
                f"License: {detail.get('source_license') or 'Not recorded'} · "
                f"Freshness: {detail.get('last_verified_date') or 'Not independently reviewed'}"
            )

            map_df = pd.DataFrame(
                [
                    {
                        "stop_name": stop["stop_name"],
                        "area_name": stop["area_name"],
                        "latitude": stop["latitude"],
                        "longitude": stop["longitude"],
                        "stop_order": stop["stop_order"],
                    }
                    for stop in stops
                ]
            )
            if not map_df.empty:
                fmap = build_network_map(
                    pd.DataFrame(
                        {
                            "route_code": [route_code] * len(map_df),
                            "route_name": [detail["route_name"]] * len(map_df),
                            "vehicle_type": [detail["vehicle_type"]] * len(map_df),
                            "verification_status": [detail["data_category"]] * len(map_df),
                            "stop_name": map_df["stop_name"],
                            "area_name": map_df["area_name"],
                            "latitude": map_df["latitude"],
                            "longitude": map_df["longitude"],
                            "stop_order": map_df["stop_order"],
                            "is_demo": [0] * len(map_df),
                        }
                    )
                )
                st_folium(fmap, height=430, width=None, returned_objects=[])

            b1, b2 = st.columns(2)
            with b1:
                if st.button("★ Save Bus", key=f"save_bus_{route_code}", width="stretch"):
                    add_favourite(
                        favourite_type="route",
                        route_code=route_code,
                        label=f"{route_code} · {detail['route_name']}",
                    )
                    st.toast("Route saved.")
            with b2:
                if st.button("Report Correction", key=f"report_route_{route_code}", width="stretch"):
                    st.session_state["active_page"] = "Contact"
                    st.rerun()

            safe_label = html.escape(f"{route_code} · {detail['route_name']}").replace("'", "\\'")
            components.html(
                f"""
                <script>
                (function() {{
                  const key = "kt_saved_buses";
                  const item = {{code: {json.dumps(route_code)}, label: {json.dumps(f"{route_code} · {detail['route_name']}")}, savedAt: new Date().toISOString()}};
                  let items = [];
                  try {{ items = JSON.parse(localStorage.getItem(key) || "[]"); }} catch (e) {{}}
                  if (!items.some(x => x.code === item.code)) {{
                    items.unshift(item);
                    localStorage.setItem(key, JSON.stringify(items.slice(0,100)));
                  }}
                }})();
                </script>
                """,
                height=0,
            )
            return

    _render_page_header(
        "Bus Routes",
        "Search and explore only the real route records stored in Karachi Transit AI.",
    )
    query = st.text_input(
        "Search by route number, name, starting point, ending point or stop",
        key="bus_directory_search",
    )
    available_types = [
        "All routes",
        *[vt for vt in VEHICLE_TYPES if db_stats["by_type"].get(vt, 0) > 0],
    ]
    category_default = str(st.session_state.get("bus_directory_category", "All routes"))
    category_index = available_types.index(category_default) if category_default in available_types else 0
    category = st.selectbox(
        "Transport category",
        available_types,
        index=category_index,
        key="bus_directory_category",
    )
    routes = get_public_routes_directory(query=query, vehicle_type=category)
    st.caption(f"{len(routes)} real route record{'s' if len(routes) != 1 else ''} match the current filters.")

    if not routes:
        st.markdown(
            '<div class="kt-empty-card"><h4>No matching routes</h4>'
            '<p>Try another route number, stop name or transport category.</p></div>',
            unsafe_allow_html=True,
        )
        return

    for route in routes:
        with st.container(border=True):
            c1, c2 = st.columns([3.4, 1.0])
            with c1:
                st.markdown(
                    f"### {html.escape(str(route['route_code']))} · {html.escape(str(route['route_name']))}"
                )
                st.write(f"**Type:** {html.escape(str(route['vehicle_type']))}")
                st.write(
                    f"{html.escape(str(route['start_stop'] or 'Start not recorded'))} "
                    f"→ {html.escape(str(route['end_stop'] or 'End not recorded'))}"
                )
                st.caption(
                    f"{int(route['stop_count'])} recorded stops · "
                    f"{route['fare_pkr'] if route['fare_verified'] else 'Fare not available'} · "
                    f"{route['data_category']}"
                )
            with c2:
                if st.button("Open Route", key=f"open_route_{route['route_code']}", width="stretch"):
                    st.session_state["selected_route_code"] = str(route["route_code"])
                    st.query_params["route"] = str(route["route_code"])
                    st.rerun()


def _render_areas_page() -> None:
    """Searchable real area and stop directory."""
    if st.session_state.get("selected_area_name"):
        area_name = str(st.session_state["selected_area_name"])
        if st.button("← Back to Areas & Stops", key="area_detail_back"):
            st.session_state["selected_area_name"] = ""
            st.query_params.pop("area", None)
            st.rerun()
        _render_page_header(area_name, "Routes and stops connected to this database location.")
        routes = get_area_routes(area_name)
        st.metric("Routes Serving Area", len(routes))
        if not routes:
            st.info("No real route record is linked to this area in the current database.")
            return
        for route in routes:
            with st.container(border=True):
                st.markdown(f"### {html.escape(str(route['route_code']))} · {html.escape(str(route['route_name']))}")
                st.caption(
                    f"{route['start_stop'] or 'Start not recorded'} → "
                    f"{route['end_stop'] or 'End not recorded'} · "
                    f"{route['vehicle_type']} · {int(route['stop_count'])} stops"
                )
                if st.button("Open Route", key=f"area_open_{area_name}_{route['route_code']}", width="stretch"):
                    st.session_state["selected_route_code"] = str(route["route_code"])
                    st.session_state["active_page"] = "Bus Routes"
                    st.rerun()
        return

    _render_page_header(
        "Areas & Stops",
        "Search Karachi locations and aliases represented by real, non-demo route records.",
    )
    query = st.text_input(
        "Search by area, landmark or stop",
        key="areas_directory_search",
        placeholder="NIPA, Gulshan-e-Iqbal, Tower",
    )
    areas = get_public_areas_directory(query=query)
    st.caption(f"{len(areas)} location group{'s' if len(areas) != 1 else ''} indexed.")

    if not areas:
        st.info("No matching location was found in the real route database.")
        return

    letters = sorted({str(area["area_name"])[0].upper() for area in areas if area["area_name"]})
    selected_letter = st.selectbox(
        "Browse alphabetically",
        ["All", *letters],
        index=0,
        key="areas_letter_filter",
    )
    if selected_letter and selected_letter != "All":
        areas = [area for area in areas if str(area["area_name"]).upper().startswith(selected_letter)]

    for area in areas:
        with st.container(border=True):
            c1, c2 = st.columns([3.3, 1.0])
            with c1:
                st.markdown(f"### {html.escape(str(area['area_name']))}")
                st.caption(
                    f"{len(area['stops'])} stop(s) · "
                    f"{len(area['route_codes'])} route(s) · "
                    f"{', '.join(area['vehicle_types']) or 'Type not recorded'}"
                )
                if area["stops"]:
                    st.write("Related stops: " + ", ".join(html.escape(stop) for stop in area["stops"][:8]))
            with c2:
                if st.button("View Area", key=f"view_area_{area['area_name']}", width="stretch"):
                    st.session_state["selected_area_name"] = str(area["area_name"])
                    st.query_params["area"] = str(area["area_name"])
                    st.rerun()


def _render_fare_guide_page() -> None:
    """Display only fares marked verified in the SQLite database."""
    _render_page_header(
        "Fare Guide",
        "Verified fare information organized by transport category.",
    )
    fare_summary = get_public_fare_summary()
    st.markdown(
        '<div class="kt-notice kt-notice-slate">'
        '<span><strong>Estimate Disclaimer:</strong> Fares shown only when the database marks a route fare as verified. '
        'Missing fares are displayed as unavailable rather than guessed.</span></div>',
        unsafe_allow_html=True,
    )
    if fare_summary.empty:
        st.markdown(
            '<div class="kt-empty-card"><h4>No verified fares recorded</h4>'
            '<p>Currently, no real route in the database has a verified numeric fare. '
            'Journey pages will state this honestly.</p></div>',
            unsafe_allow_html=True,
        )
        return

    for row in fare_summary.to_dict(orient="records"):
        with st.container(border=True):
            st.markdown(f"### {html.escape(str(row['vehicle_type']))}")
            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("Verified Routes", int(row["verified_route_count"]))
            with c2:
                st.metric("Minimum Fare", f"Rs. {float(row['minimum_fare_pkr']):,.0f}")
            with c3:
                st.metric("Maximum Fare", f"Rs. {float(row['maximum_fare_pkr']):,.0f}")

    st.caption("Fare source, effective date and review status are available through the route detail page.")


def _render_saved_page() -> None:
    """Saved routes and journeys, combining SQLite records with browser-local storage."""
    _render_page_header(
        "Saved Buses",
        "Reopen useful routes and journeys. Browser-local saves remain on this device.",
    )
    st.caption(
        "Browser-local saving does not require an account. It is not synchronized across devices."
    )
    favourites = get_favourites()
    if favourites:
        for fav in favourites:
            with st.container(border=True):
                c1, c2 = st.columns([3.5, 1.0])
                with c1:
                    st.markdown(f"**{html.escape(str(fav['label'] or fav['route_code']))}**")
                    st.caption(f"Saved type: {fav['favourite_type']}")
                with c2:
                    if st.button("Remove", key=f"remove_fav_{fav['id']}", width="stretch"):
                        remove_favourite(int(fav["id"]))
                        st.toast("Saved item removed.")
                        st.rerun()
                if fav["favourite_type"] == "route" and fav["route_code"]:
                    if st.button("Open Saved Bus", key=f"open_saved_route_{fav['id']}", width="stretch"):
                        st.session_state["selected_route_code"] = str(fav["route_code"])
                        st.session_state["active_page"] = "Bus Routes"
                        st.rerun()
                elif fav["favourite_type"] == "journey":
                    if st.button("Plan Again", key=f"plan_saved_{fav['id']}", width="stretch"):
                        _open_journey_search(
                            str(fav["origin_name"]),
                            str(fav["destination_name"]),
                        )
    else:
        st.info("No server-session favourites have been saved yet.")

    st.markdown("### Browser-saved journeys")
    components.html(
        """
        <div id="savedJourneys" style="font-family:Arial,sans-serif;color:#334155;"></div>
        <script>
        const saved = document.getElementById("savedJourneys");
        let items = [];
        try { items = JSON.parse(localStorage.getItem("kt_saved_journeys") || "[]"); } catch (e) {}
        if (!items.length) {
          saved.innerHTML = "<p>No browser-saved journeys yet.</p>";
        } else {
          saved.innerHTML = "<ul>" + items.map((item, index) =>
            '<li style="margin:.55rem 0;"><a href="?page=Plan%20Journey&origin=' +
            encodeURIComponent(item.origin) + '&destination=' + encodeURIComponent(item.destination) +
            '" style="color:#0D9488;font-weight:700;text-decoration:none;">' +
            item.label.replace(/[&<>\"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":\"&#39;\"}[c])) +
            '</a> <button data-remove=\"' + index + '\" style=\"margin-left:.5rem;border:1px solid #CBD5E1;border-radius:6px;background:white;color:#475569;cursor:pointer;\">Remove</button></li>'
          ).join("") + "</ul>";
          saved.querySelectorAll("button[data-remove]").forEach(button => {
            button.addEventListener("click", () => {
              items.splice(Number(button.dataset.remove), 1);
              localStorage.setItem("kt_saved_journeys", JSON.stringify(items));
              location.reload();
            });
          });
        }
        </script>
        """,
        height=220,
    )

    st.markdown("### Browser-saved buses")
    components.html(
        """
        <div id="saved" style="font-family:Arial,sans-serif;color:#334155;"></div>
        <script>
        const saved = document.getElementById("saved");
        let items = [];
        try { items = JSON.parse(localStorage.getItem("kt_saved_buses") || "[]"); } catch (e) {}
        if (!items.length) {
          saved.innerHTML = "<p>No browser-saved buses yet. Open a route and choose Save Bus.</p>";
        } else {
          saved.innerHTML = "<ul>" + items.map((item, index) =>
            '<li style="margin:.55rem 0;"><a href="?route=' + encodeURIComponent(item.code) +
            '" style="color:#0D9488;font-weight:700;text-decoration:none;">' +
            item.label.replace(/[&<>\"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":\"&#39;\"}[c])) +
            '</a> <button data-remove=\"' + index + '\" style=\"margin-left:.5rem;border:1px solid #CBD5E1;border-radius:6px;background:white;color:#475569;cursor:pointer;\">Remove</button></li>'
          ).join("") + "</ul>";
          saved.querySelectorAll("button[data-remove]").forEach(button => {
            button.addEventListener("click", () => {
              items.splice(Number(button.dataset.remove), 1);
              localStorage.setItem("kt_saved_buses", JSON.stringify(items));
              location.reload();
            });
          });
        }
        </script>
        """,
        height=260,
    )


def _render_about_page() -> None:
    """Honest public product and data policy page."""
    _render_page_header(
        "About Karachi Transit AI",
        "An original passenger mobility website for exploring Karachi transport information.",
    )
    st.markdown(
        """
        ### Our purpose
        Karachi Transit AI helps passengers explore routes, stops, fares and useful journey options using
        the records stored in this application. It does not claim to provide live vehicle tracking or live traffic.

        ### Data honesty
        - Imported records are distinguished from independently verified routes.
        - Demo data is excluded from normal public journey searches.
        - Unknown fares remain unavailable.
        - Coordinate proximity links are not presented as pedestrian-verified walking routes.
        - AI responses must explain database results and must not invent transport information.

        ### Data sources
        Source-attribution is shown on route details where available. Licensed datasets, authority-published
        records and unverified imports remain clearly categorized.

        ### Technology
        Python, Streamlit, SQLite, Pandas and Folium provide the application and database-grounded journey experience.
        """
    )
    if st.button("Open Data & Admin Tools", key="about_admin", width="stretch"):
        st.session_state["active_page"] = "Transport Information"
        st.session_state["show_admin_panel"] = True
        st.rerun()


def _render_contact_page() -> None:
    """Correction submission and moderation-ready passenger feedback form."""
    _render_page_header(
        "Contact / Report a Correction",
        "Submit outdated or incorrect route information for review. Community reports do not become verified data.",
    )
    with st.form("correction_report_form", clear_on_submit=True):
        route_code = st.text_input("Route number or name", placeholder="Example: ZEN-11-A")
        stop_name = st.text_input("Related stop or area", placeholder="Example: NIPA Chowrangi")
        correction_type = st.selectbox(
            "Correction type",
            [
                "Incorrect route",
                "Incorrect stop sequence",
                "Missing stop",
                "Outdated route information",
                "Incorrect fare",
                "Incorrect area name",
                "Other",
            ],
        )
        current_information = st.text_area("Current information", placeholder="Describe what the app currently says")
        suggested_correction = st.text_area("Suggested correction", placeholder="Describe the correction")
        evidence_url = st.text_input("Evidence or reference URL (optional)")
        details = st.text_area("Additional details")
        submitted = st.form_submit_button("Submit Correction", type="primary")
        if submitted:
            message_parts = [details.strip()]
            if current_information.strip():
                message_parts.append(f"Current: {current_information.strip()}")
            if suggested_correction.strip():
                message_parts.append(f"Suggested: {suggested_correction.strip()}")
            message = " | ".join(part for part in message_parts if part)
            ok, result = submit_passenger_feedback(
                feedback_type=correction_type,
                route_code=route_code,
                stop_name=stop_name,
                message=message or suggested_correction or current_information,
                current_information=current_information,
                suggested_correction=suggested_correction,
                evidence_url=evidence_url,
            )
            if ok:
                st.success(result)
            else:
                st.error(result)
# --- Main App Shell ---
_render_navbar()

page = st.session_state["active_page"]
if page == "Home":
    _render_home_page()
elif page == "Plan Journey":
    _render_plan_journey_page()
elif page == "Bus Routes":
    _render_bus_routes_page()
elif page == "Areas & Stops":
    _render_areas_page()
elif page == "Fare Guide":
    _render_fare_guide_page()
elif page == "Saved Buses":
    _render_saved_page()
elif page == "AI Assistant":
    _render_ai_assistant_page()
elif page == "Traffic Alerts":
    _render_traffic_alerts_page()
elif page == "About Us":
    _render_about_page()
elif page == "Contact":
    _render_contact_page()
elif page == "Transport Information":
    _render_transport_info_page()

_render_footer()
