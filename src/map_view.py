"""Folium + OpenStreetMap builders for large Karachi route networks and 0/1/2-transfer journeys."""

from __future__ import annotations

import html
import math
from typing import Dict, List, Optional, Sequence, Tuple

import folium
import pandas as pd

from src.config import KARACHI_CENTER, KARACHI_DEFAULT_ZOOM, VEHICLE_COLORS
from src.route_finder import JourneyOption


def _is_valid_coord(lat: object, lon: object) -> bool:
    try:
        lat_f = float(lat)  # type: ignore[arg-type]
        lon_f = float(lon)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    if math.isnan(lat_f) or math.isnan(lon_f):
        return False
    return -90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0


def _base_map() -> folium.Map:
    return folium.Map(
        location=list(KARACHI_CENTER),
        zoom_start=KARACHI_DEFAULT_ZOOM,
        tiles="OpenStreetMap",
        control_scale=True,
    )


def _fit_to_points(m: folium.Map, points: List[Tuple[float, float]]) -> None:
    if not points:
        return
    if len(points) == 1:
        m.location = [points[0][0], points[0][1]]
        m.zoom_start = 14
        return
    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    m.fit_bounds([[min(lats), min(lons)], [max(lats), max(lons)]], padding=(35, 35))


def build_network_map(
    routes_df: pd.DataFrame,
    vehicle_types: Optional[Sequence[str]] = None,
    max_stop_markers: int = 260,
) -> folium.Map:
    """Plot Karachi routes and stops on OpenStreetMap, skipping stops with missing coordinates honestly."""
    m = _base_map()
    if routes_df is None or routes_df.empty:
        return m

    df = routes_df.dropna(subset=["stop_name", "latitude", "longitude"]).copy()
    if vehicle_types:
        allowed = {v.lower() for v in vehicle_types}
        df = df[df["vehicle_type"].astype(str).str.lower().isin(allowed)]
    if df.empty:
        return m

    all_points: List[Tuple[float, float]] = []
    seen_stops: Dict[str, Tuple[float, float, List[str]]] = {}

    for route_code, group in df.groupby("route_code", sort=True):
        group = group.sort_values("stop_order")
        first = group.iloc[0]
        vtype = str(first["vehicle_type"])
        rname = str(first["route_name"])
        status = str(first.get("verification_status", "Unverified"))
        color = VEHICLE_COLORS.get(vtype, "#0B4F6C")

        coords: List[Tuple[float, float]] = []
        for _, row in group.iterrows():
            if not _is_valid_coord(row["latitude"], row["longitude"]):
                continue
            lat, lon = float(row["latitude"]), float(row["longitude"])
            coords.append((lat, lon))
            all_points.append((lat, lon))
            stop_name = str(row["stop_name"]).strip()
            entry = seen_stops.setdefault(stop_name, (lat, lon, []))
            label = f"{route_code} ({vtype})"
            if label not in entry[2]:
                entry[2].append(label)

        if len(coords) >= 2:
            tooltip = f"{route_code} • {vtype} ({status})"
            popup_html = (
                f"<b>{html.escape(str(route_code))}</b><br>"
                f"{html.escape(rname)}<br>"
                f"Type: {html.escape(vtype)}<br>"
                f"Status: <b>{html.escape(status)}</b>"
            )
            folium.PolyLine(
                locations=coords,
                color=color,
                weight=3.2,
                opacity=0.68,
                tooltip=tooltip,
                popup=folium.Popup(popup_html, max_width=270),
            ).add_to(m)

    # Render highest-connectivity stops first so large networks stay fast and readable
    ranked_stops = sorted(seen_stops.items(), key=lambda kv: (-len(kv[1][2]), kv[0]))[:max_stop_markers]
    for stop_name, (lat, lon, routes_list) in ranked_stops:
        preview = ", ".join(routes_list[:6]) + (f" (+{len(routes_list) - 6} more)" if len(routes_list) > 6 else "")
        popup_html = f"<b>{html.escape(stop_name)}</b><br>Routes ({len(routes_list)}): {html.escape(preview)}"
        radius = 6 if len(routes_list) >= 5 else 4
        folium.CircleMarker(
            location=[lat, lon],
            radius=radius,
            color="#0A1628",
            weight=1.2,
            fill=True,
            fill_color="#0D9488" if len(routes_list) >= 5 else "#FFFFFF",
            fill_opacity=0.92,
            tooltip=f"{stop_name} ({len(routes_list)} routes)",
            popup=folium.Popup(popup_html, max_width=260),
        ).add_to(m)

    _fit_to_points(m, all_points)
    return m


def build_journey_map(
    journey: JourneyOption,
    active_alerts: Optional[List[Dict[str, object]]] = None,
) -> folium.Map:
    """Plot a 0/1/2-transfer journey with endpoints, transfer hubs, walking links, and alert pins."""
    m = _base_map()
    all_points: List[Tuple[float, float]] = []
    dash_styles = [None, "10, 8", "4, 8"]

    for idx, leg in enumerate(journey.legs):
        color = VEHICLE_COLORS.get(leg.vehicle_type, "#0B4F6C")
        leg_coords: List[Tuple[float, float]] = []
        for stop in leg.stops:
            if not _is_valid_coord(stop.latitude, stop.longitude):
                continue
            lat, lon = float(stop.latitude), float(stop.longitude)
            leg_coords.append((lat, lon))
            all_points.append((lat, lon))

        if len(leg_coords) >= 2:
            popup_html = (
                f"<b>Leg {idx + 1}: {html.escape(leg.route_code)}</b><br>"
                f"{html.escape(leg.route_name)}<br>"
                f"{html.escape(leg.boarding_stop)} → {html.escape(leg.dropoff_stop)}<br>"
                f"Type: {html.escape(leg.vehicle_type)}<br>"
                f"Status: <b>{html.escape(leg.verification_status)}</b>"
            )
            folium.PolyLine(
                locations=leg_coords,
                color=color,
                weight=6,
                opacity=0.92,
                dash_array=dash_styles[idx % len(dash_styles)],
                tooltip=f"Leg {idx + 1}: {leg.vehicle_type} {leg.route_code}",
                popup=folium.Popup(popup_html, max_width=280),
            ).add_to(m)

        # Draw walking transfer dotted connector if present
        if idx < len(journey.walking_transfers) and journey.walking_transfers[idx] is not None:
            next_leg = journey.legs[idx + 1]
            s_from = leg.stops[-1]
            s_to = next_leg.stops[0]
            wt = journey.walking_transfers[idx]
            if wt and _is_valid_coord(s_from.latitude, s_from.longitude) and _is_valid_coord(s_to.latitude, s_to.longitude):
                folium.PolyLine(
                    locations=[(float(s_from.latitude), float(s_from.longitude)), (float(s_to.latitude), float(s_to.longitude))],
                    color="#0F172A",
                    weight=3,
                    opacity=0.85,
                    dash_array="3, 6",
                    tooltip=f"Walk ~{wt.distance_meters:.0f} m ({wt.from_stop} → {wt.to_stop})",
                ).add_to(m)

        # Intermediate stops
        for stop in leg.stops:
            if not _is_valid_coord(stop.latitude, stop.longitude):
                continue
            if stop.stop_name in (journey.origin, journey.destination) or stop.stop_name in journey.transfer_stops:
                continue
            folium.CircleMarker(
                location=[float(stop.latitude), float(stop.longitude)],
                radius=5.5,
                color=color,
                weight=2,
                fill=True,
                fill_color="#FFFFFF",
                fill_opacity=1.0,
                tooltip=f"{stop.stop_name} ({leg.route_code})",
                popup=folium.Popup(
                    f"<b>{html.escape(stop.stop_name)}</b><br>Route: {html.escape(leg.route_code)}",
                    max_width=220,
                ),
            ).add_to(m)

    # Pickup marker
    start_stop = journey.legs[0].stops[0]
    if _is_valid_coord(start_stop.latitude, start_stop.longitude):
        folium.Marker(
            location=[float(start_stop.latitude), float(start_stop.longitude)],
            tooltip=f"Pickup: {start_stop.stop_name}",
            popup=folium.Popup(
                f"<b>PICKUP</b><br>{html.escape(start_stop.stop_name)}<br>"
                f"Board: {html.escape(journey.legs[0].vehicle_type)} {html.escape(journey.legs[0].route_code)}",
                max_width=240,
            ),
            icon=folium.Icon(color="green", icon="play", prefix="fa"),
        ).add_to(m)

    # Transfer marker(s) for 1-transfer and 2-transfer journeys
    for t_idx in range(len(journey.legs) - 1):
        t_stop = journey.legs[t_idx].stops[-1]
        next_leg = journey.legs[t_idx + 1]
        if _is_valid_coord(t_stop.latitude, t_stop.longitude):
            folium.Marker(
                location=[float(t_stop.latitude), float(t_stop.longitude)],
                tooltip=f"Transfer {t_idx + 1}: {t_stop.stop_name}",
                popup=folium.Popup(
                    f"<b>TRANSFER {t_idx + 1}</b><br>{html.escape(t_stop.stop_name)}<br>"
                    f"Switch from {html.escape(journey.legs[t_idx].route_code)} to {html.escape(next_leg.route_code)}",
                    max_width=250,
                ),
                icon=folium.Icon(color="orange", icon="exchange", prefix="fa"),
            ).add_to(m)

    # Destination marker
    end_stop = journey.legs[-1].stops[-1]
    if _is_valid_coord(end_stop.latitude, end_stop.longitude):
        folium.Marker(
            location=[float(end_stop.latitude), float(end_stop.longitude)],
            tooltip=f"Destination: {end_stop.stop_name}",
            popup=folium.Popup(
                f"<b>DESTINATION</b><br>{html.escape(end_stop.stop_name)}<br>"
                f"Exit: {html.escape(journey.legs[-1].route_code)}",
                max_width=240,
            ),
            icon=folium.Icon(color="red", icon="flag-checkered", prefix="fa"),
        ).add_to(m)

    # Matching active alerts along journey stops
    if active_alerts:
        stop_coords = {
            s.stop_name.lower(): (float(s.latitude), float(s.longitude))
            for leg in journey.legs
            for s in leg.stops
            if _is_valid_coord(s.latitude, s.longitude)
        }
        for alert in active_alerts:
            loc_l = str(alert.get("location", "")).strip().lower()
            coord = stop_coords.get(loc_l)
            if not coord:
                continue
            label = str(alert.get("verification_label", "DEMO ALERT, NOT VERIFIED"))
            folium.CircleMarker(
                location=[coord[0] + 0.0018, coord[1] + 0.0018],
                radius=8,
                color="#B42318" if alert.get("is_verified") else "#B54708",
                weight=2,
                fill=True,
                fill_color="#FEE4E2" if alert.get("is_verified") else "#FEF0C7",
                fill_opacity=0.95,
                tooltip=f"Alert at {alert.get('location')}: {alert.get('title')}",
                popup=folium.Popup(
                    f"<b>{html.escape(label)}</b><br>"
                    f"<b>{html.escape(str(alert.get('title', '')))}</b><br>"
                    f"{html.escape(str(alert.get('description', '')))}",
                    max_width=260,
                ),
            ).add_to(m)

    _fit_to_points(m, all_points)
    return m
