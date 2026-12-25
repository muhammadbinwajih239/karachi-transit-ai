"""Direct and one-transfer route finder with strict fare verification rules."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd


@dataclass
class StopInfo:
    """Single stop along a route leg."""

    stop_name: str
    area_name: str
    latitude: float
    longitude: float
    stop_order: int


@dataclass
class RouteLeg:
    """One vehicle boarding leg from boarding_stop to dropoff_stop."""

    route_code: str
    route_name: str
    vehicle_type: str
    boarding_stop: str
    dropoff_stop: str
    stops: List[StopInfo]
    direction: str  # "Forward" or "Reverse"
    fare_pkr: Optional[float]
    fare_verified: bool
    fare_note: str
    is_demo: bool
    verification_status: str
    source_name: str

    @property
    def stops_traveled(self) -> int:
        """Number of stop-to-stop hops on this leg."""
        return max(0, len(self.stops) - 1)


@dataclass
class JourneyOption:
    """Complete direct or one-transfer public transport journey."""

    origin: str
    destination: str
    legs: List[RouteLeg]
    transfer_stop: Optional[str] = None
    plain_steps: List[str] = field(default_factory=list)

    @property
    def transfer_count(self) -> int:
        return max(0, len(self.legs) - 1)

    @property
    def total_hops(self) -> int:
        return sum(leg.stops_traveled for leg in self.legs)

    @property
    def has_demo_data(self) -> bool:
        return any(leg.is_demo for leg in self.legs)

    @property
    def all_fares_verified(self) -> bool:
        return all(
            leg.fare_verified and leg.fare_pkr is not None and leg.fare_pkr > 0
            for leg in self.legs
        )

    @property
    def total_verified_fare_pkr(self) -> Optional[float]:
        if not self.all_fares_verified:
            return None
        return round(sum(float(leg.fare_pkr or 0.0) for leg in self.legs), 2)

    @property
    def fare_display(self) -> str:
        """Only display a numeric fare when reliable verified data exists for all legs."""
        if self.all_fares_verified:
            total = self.total_verified_fare_pkr
            if total is not None:
                return f"Rs. {total:,.0f} (verified estimate)"
        if self.has_demo_data:
            return "Not available (DEMO DATA — unverified fares are hidden)"
        return "Not available (no verified fare recorded)"

    @property
    def verification_label(self) -> str:
        if self.has_demo_data:
            return "DEMO DATA, NOT VERIFIED"
        return "USER-PROVIDED / VERIFIED"


def _build_route_records(
    routes_df: pd.DataFrame,
    vehicle_types: Optional[Sequence[str]] = None,
) -> Dict[str, Dict[str, object]]:
    """Group flat DataFrame rows into structured route records ordered by stop_order."""
    if routes_df is None or routes_df.empty:
        return {}

    df = routes_df.dropna(subset=["stop_name"]).copy()
    if vehicle_types:
        allowed = {v.lower() for v in vehicle_types}
        df = df[df["vehicle_type"].astype(str).str.lower().isin(allowed)]

    routes: Dict[str, Dict[str, object]] = {}
    for route_code, group in df.groupby("route_code", sort=True):
        group = group.sort_values("stop_order")
        first = group.iloc[0]

        fare_raw = first.get("fare_pkr")
        fare_pkr: Optional[float] = None
        if fare_raw is not None and not (isinstance(fare_raw, float) and math.isnan(fare_raw)):
            try:
                fare_pkr = float(fare_raw)
            except (TypeError, ValueError):
                fare_pkr = None

        stops: List[StopInfo] = []
        for _, row in group.iterrows():
            stops.append(
                StopInfo(
                    stop_name=str(row["stop_name"]).strip(),
                    area_name=str(row.get("area_name", "") or "").strip(),
                    latitude=float(row["latitude"]),
                    longitude=float(row["longitude"]),
                    stop_order=int(row["stop_order"]),
                )
            )

        routes[str(route_code)] = {
            "route_code": str(route_code),
            "route_name": str(first["route_name"]),
            "vehicle_type": str(first["vehicle_type"]),
            "bidirectional": bool(int(first.get("bidirectional", 1))),
            "fare_pkr": fare_pkr,
            "fare_verified": bool(int(first.get("fare_verified", 0))) and not bool(int(first.get("is_demo", 1))),
            "fare_note": str(first.get("fare_note", "") or "").strip(),
            "is_demo": bool(int(first.get("is_demo", 1))),
            "verification_status": str(first.get("verification_status", "DEMO DATA, NOT VERIFIED")),
            "source_name": str(first.get("source_name", "") or "").strip(),
            "stops": stops,
        }
    return routes


def _slice_leg(route: Dict[str, object], start_name: str, end_name: str) -> Optional[RouteLeg]:
    """Return a RouteLeg if route connects start_name to end_name (respecting direction)."""
    stops: List[StopInfo] = route["stops"]  # type: ignore[assignment]
    lower_names = [s.stop_name.lower() for s in stops]
    start_l = start_name.strip().lower()
    end_l = end_name.strip().lower()

    if start_l == end_l or start_l not in lower_names or end_l not in lower_names:
        return None

    idx_start = lower_names.index(start_l)
    idx_end = lower_names.index(end_l)

    if idx_start < idx_end:
        segment = stops[idx_start : idx_end + 1]
        direction = "Forward"
    elif route["bidirectional"]:
        segment = list(reversed(stops[idx_end : idx_start + 1]))
        direction = "Reverse"
    else:
        return None

    return RouteLeg(
        route_code=str(route["route_code"]),
        route_name=str(route["route_name"]),
        vehicle_type=str(route["vehicle_type"]),
        boarding_stop=segment[0].stop_name,
        dropoff_stop=segment[-1].stop_name,
        stops=segment,
        direction=direction,
        fare_pkr=route["fare_pkr"],  # type: ignore[arg-type]
        fare_verified=bool(route["fare_verified"]),
        fare_note=str(route["fare_note"]),
        is_demo=bool(route["is_demo"]),
        verification_status=str(route["verification_status"]),
        source_name=str(route["source_name"]),
    )


def _format_plain_steps(legs: List[RouteLeg], transfer_stop: Optional[str]) -> List[str]:
    """Generate beginner-friendly, easy-to-read step-by-step journey instructions."""
    steps: List[str] = []
    if len(legs) == 1:
        leg = legs[0]
        stop_word = "stop" if leg.stops_traveled == 1 else "stops"
        steps.append(
            f"1. Go to {leg.boarding_stop} and board {leg.vehicle_type} {leg.route_code} ({leg.route_name})."
        )
        steps.append(
            f"2. Stay on board for {leg.stops_traveled} {stop_word} until you reach {leg.dropoff_stop}."
        )
        steps.append(f"3. Get off at {leg.dropoff_stop}.")
    elif len(legs) == 2:
        leg1, leg2 = legs[0], legs[1]
        w1 = "stop" if leg1.stops_traveled == 1 else "stops"
        w2 = "stop" if leg2.stops_traveled == 1 else "stops"
        steps.append(
            f"1. Go to {leg1.boarding_stop} and board {leg1.vehicle_type} {leg1.route_code} ({leg1.route_name})."
        )
        steps.append(f"2. Ride for {leg1.stops_traveled} {w1} and get off at {transfer_stop}.")
        steps.append(
            f"3. Transfer at {transfer_stop} to {leg2.vehicle_type} {leg2.route_code} ({leg2.route_name})."
        )
        steps.append(
            f"4. Stay on board for {leg2.stops_traveled} {w2} and get off at your destination, {leg2.dropoff_stop}."
        )

    if any(leg.is_demo for leg in legs):
        steps.append("Note: This journey uses DEMO DATA, NOT VERIFIED. Confirm real routes locally before traveling.")
    return steps


def find_routes(
    routes_df: pd.DataFrame,
    origin: str,
    destination: str,
    vehicle_types: Optional[Sequence[str]] = None,
    max_results: int = 8,
) -> List[JourneyOption]:
    """Find direct and one-transfer routes between origin and destination.

    Results are sorted by fewest transfers first, then fewest total stop hops.
    """
    origin_clean = (origin or "").strip()
    dest_clean = (destination or "").strip()
    if not origin_clean or not dest_clean or origin_clean.lower() == dest_clean.lower():
        return []

    routes = _build_route_records(routes_df, vehicle_types=vehicle_types)
    if not routes:
        return []

    journeys: List[JourneyOption] = []
    seen_signatures = set()

    # 1. Direct routes (0 transfers)
    for route in routes.values():
        leg = _slice_leg(route, origin_clean, dest_clean)
        if leg is not None:
            sig = (leg.route_code,)
            if sig not in seen_signatures:
                seen_signatures.add(sig)
                journeys.append(
                    JourneyOption(
                        origin=leg.boarding_stop,
                        destination=leg.dropoff_stop,
                        legs=[leg],
                        transfer_stop=None,
                        plain_steps=_format_plain_steps([leg], None),
                    )
                )

    # 2. One-transfer routes (1 transfer)
    route_list = list(routes.values())
    for r1 in route_list:
        stops1 = {s.stop_name for s in r1["stops"]}  # type: ignore[union-attr]
        origin_match = next((s for s in stops1 if s.lower() == origin_clean.lower()), None)
        if not origin_match:
            continue

        for r2 in route_list:
            if r1["route_code"] == r2["route_code"]:
                continue
            stops2 = {s.stop_name for s in r2["stops"]}  # type: ignore[union-attr]
            dest_match = next((s for s in stops2 if s.lower() == dest_clean.lower()), None)
            if not dest_match:
                continue

            # Common intermediate stops usable as a transfer point
            common = sorted(
                s for s in stops1.intersection(stops2)
                if s.lower() not in (origin_clean.lower(), dest_clean.lower())
            )
            for transfer_stop in common:
                leg1 = _slice_leg(r1, origin_match, transfer_stop)
                leg2 = _slice_leg(r2, transfer_stop, dest_match)
                if leg1 is None or leg2 is None:
                    continue
                sig = (leg1.route_code, transfer_stop.lower(), leg2.route_code)
                if sig in seen_signatures:
                    continue
                seen_signatures.add(sig)
                journeys.append(
                    JourneyOption(
                        origin=leg1.boarding_stop,
                        destination=leg2.dropoff_stop,
                        legs=[leg1, leg2],
                        transfer_stop=transfer_stop,
                        plain_steps=_format_plain_steps([leg1, leg2], transfer_stop),
                    )
                )

    # Sort: direct routes first, then fewest hops, then demo status (verified first), then route code
    journeys.sort(
        key=lambda j: (
            j.transfer_count,
            j.total_hops,
            1 if j.has_demo_data else 0,
            tuple(leg.route_code for leg in j.legs),
        )
    )
    return journeys[:max_results]


# Friendly short aliases for matching natural-language queries in English & Roman Urdu
_STOP_ALIAS_KEYWORDS: Dict[str, str] = {
    "tower": "Merewether Tower",
    "merewether": "Merewether Tower",
    "numaish": "Numaish Chowrangi",
    "nipa": "NIPA Chowrangi",
    "university": "University Road Hub",
    "university road": "University Road Hub",
    "malir": "Malir Halt",
    "shahrah": "Tariq Road",
    "gulshan": "Hassan Square",
}


def extract_origin_destination(text: str, known_stops: Sequence[str]) -> Tuple[Optional[str], Optional[str]]:
    """Detect origin and destination stops from English or Roman Urdu questions.

    Examples:
    - "How do I get from Saddar to NIPA?" -> ("Saddar", "NIPA Chowrangi")
    - "Clifton se Malir Halt kaise jaun?" -> ("Clifton", "Malir Halt")
    """
    if not text or not known_stops:
        return None, None

    lowered = re.sub(r"\s+", " ", text.lower()).strip()
    stop_lookup = {s.lower(): s for s in known_stops}

    # Build match candidates: full stop names + aliases pointing to existing stops
    candidates: List[Tuple[str, str]] = [(s.lower(), s) for s in known_stops]
    for alias, target in _STOP_ALIAS_KEYWORDS.items():
        if target.lower() in stop_lookup:
            candidates.append((alias, stop_lookup[target.lower()]))
    # Sort longest phrase first so "University Road Hub" matches before "University"
    candidates.sort(key=lambda pair: len(pair[0]), reverse=True)

    # Locate non-overlapping occurrences ordered by character position
    hits: List[Tuple[int, int, str]] = []
    for phrase, canonical in candidates:
        pattern = r"\b" + re.escape(phrase) + r"\b"
        for match in re.finditer(pattern, lowered):
            start, end = match.span()
            if any(not (end <= h_start or start >= h_end) for h_start, h_end, _ in hits):
                continue
            hits.append((start, end, canonical))

    hits.sort(key=lambda x: x[0])

    # Deduplicate consecutive identical stop matches
    unique_stops: List[str] = []
    for _, _, stop_name in hits:
        if stop_name not in unique_stops:
            unique_stops.append(stop_name)

    if len(unique_stops) >= 2:
        return unique_stops[0], unique_stops[1]
    if len(unique_stops) == 1:
        return unique_stops[0], None
    return None, None
