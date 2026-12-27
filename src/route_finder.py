"""0/1/2-transfer Karachi route finder with shared stop IDs, verified walking transfers, and strict fare safety."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

import pandas as pd

from src.stop_matcher import (
    extract_and_resolve_trip,
    normalize_text,
)


@dataclass
class StopInfo:
    """Single stop along a route leg."""

    stop_name: str
    area_name: str
    latitude: Optional[float]
    longitude: Optional[float]
    stop_order: int
    stop_id: Optional[int] = None


@dataclass
class WalkingTransfer:
    """Coordinate-verified walking transfer between two distinct stops."""

    from_stop: str
    to_stop: str
    distance_meters: float
    note: str
    from_stop_id: Optional[int] = None
    to_stop_id: Optional[int] = None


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
    data_category: str = "Unverified"
    operating_status: str = "Unknown"
    source_url: str = ""
    date_imported: str = ""
    last_verified_date: str = ""

    @property
    def stops_traveled(self) -> int:
        return max(0, len(self.stops) - 1)


@dataclass
class JourneyOption:
    """Complete direct, 1-transfer, or 2-transfer public transport journey."""

    origin: str
    destination: str
    legs: List[RouteLeg]
    transfer_stop: Optional[str] = None
    transfer_stops: List[str] = field(default_factory=list)
    walking_transfers: List[Optional[WalkingTransfer]] = field(default_factory=list)
    plain_steps: List[str] = field(default_factory=list)
    estimated_time_min: Optional[int] = None  # Never fabricated; None unless reliable data provides it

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
    def has_inactive_route(self) -> bool:
        return any("inactive" in leg.operating_status.lower() for leg in self.legs)

    @property
    def all_fares_verified(self) -> bool:
        return all(
            leg.fare_verified and leg.fare_pkr is not None and leg.fare_pkr > 0 and not leg.is_demo
            for leg in self.legs
        )

    @property
    def total_verified_fare_pkr(self) -> Optional[float]:
        if not self.all_fares_verified:
            return None
        return round(sum(float(leg.fare_pkr or 0.0) for leg in self.legs), 2)

    @property
    def fare_display(self) -> str:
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
        cats = {leg.data_category for leg in self.legs}
        if cats == {"Independently verified"}:
            return "Independently verified"
        if "Unverified" in cats:
            return "Unverified"
        if "Source-published" in cats:
            return "Source-published"
        if "Community-reported" in cats:
            return "Community-reported"
        return "Unverified"

    @property
    def freshness_label(self) -> str:
        if self.has_demo_data:
            return "Illustrative demo - not an operating route"
        cats = {leg.data_category for leg in self.legs}
        if "Independently verified" in cats:
            return "Independently verified operational information"
        if "Source-published" in cats:
            return "Authority-published - freshness and active operations need confirmation"
        if "Unverified" in cats:
            return "2024 imported dataset - not guaranteed current"
        if "Community-reported" in cats:
            return "Community-reported - independently unverified"
        return "Unverified - freshness unknown"


def _safe_float(val: object) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _safe_int(val: object) -> Optional[int]:
    f = _safe_float(val)
    return None if f is None else int(f)


def _node_key(stop: StopInfo) -> str:
    """Strict transfer identity key: uses stop_id when available, else exact lowercase name."""
    if stop.stop_id is not None:
        return f"id:{stop.stop_id}"
    return f"nm:{stop.stop_name.strip().lower()}"


def _build_route_records(
    routes_df: pd.DataFrame,
    vehicle_types: Optional[Sequence[str]] = None,
    include_demo: bool = True,
) -> Dict[str, Dict[str, object]]:
    """Group flat DataFrame rows into structured route records ordered by stop_order."""
    if routes_df is None or routes_df.empty:
        return {}

    df = routes_df.dropna(subset=["stop_name"]).copy()
    if not include_demo and "is_demo" in df.columns:
        df = df[df["is_demo"].fillna(0).astype(int) == 0]
    if vehicle_types:
        allowed = {v.lower() for v in vehicle_types}
        df = df[df["vehicle_type"].astype(str).str.lower().isin(allowed)]

    routes: Dict[str, Dict[str, object]] = {}
    for route_code, group in df.groupby("route_code", sort=True):
        group = group.sort_values("stop_order")
        first = group.iloc[0]
        is_demo = bool(int(first.get("is_demo", 0) or 0))
        fare_pkr = _safe_float(first.get("fare_pkr"))
        fare_verified = bool(int(first.get("fare_verified", 0) or 0)) and not is_demo

        stops: List[StopInfo] = []
        key_positions: Dict[str, List[int]] = {}
        for _, row in group.iterrows():
            sinfo = StopInfo(
                stop_name=str(row["stop_name"]).strip(),
                area_name=str(row.get("area_name", "") or "").strip(),
                latitude=_safe_float(row.get("latitude")),
                longitude=_safe_float(row.get("longitude")),
                stop_order=int(row["stop_order"]),
                stop_id=_safe_int(row.get("stop_id")),
            )
            pos = len(stops)
            stops.append(sinfo)
            key_positions.setdefault(_node_key(sinfo), []).append(pos)

        routes[str(route_code)] = {
            "route_code": str(route_code),
            "route_name": str(first["route_name"]),
            "vehicle_type": str(first["vehicle_type"]),
            "bidirectional": bool(int(first.get("bidirectional", 1) if pd.notna(first.get("bidirectional", 1)) else 1)),
            "fare_pkr": fare_pkr,
            "fare_verified": fare_verified,
            "fare_note": str(first.get("fare_note", "") or "").strip(),
            "is_demo": is_demo,
            "data_category": str(first.get("data_category", "Demo" if is_demo else "Unverified") or "Unverified"),
            "operating_status": str(first.get("operating_status", "Unknown") or "Unknown"),
            "verification_status": str(first.get("verification_status", "DEMO DATA, NOT VERIFIED" if is_demo else "Unverified")),
            "source_name": str(first.get("source_name", "") or "").strip(),
            "source_url": str(first.get("source_url", "") or "").strip(),
            "date_imported": str(first.get("date_imported", "") or "").strip(),
            "last_verified_date": str(first.get("last_verified_date", "") or "").strip(),
            "stops": stops,
            "key_positions": key_positions,
        }
    return routes


def _slice_leg_by_keys(route: Dict[str, object], start_key: str, end_key: str) -> Optional[RouteLeg]:
    """Slice shortest valid RouteLeg on route between start_key and end_key (respecting direction)."""
    if start_key == end_key:
        return None
    kp: Dict[str, List[int]] = route["key_positions"]  # type: ignore[assignment]
    if start_key not in kp or end_key not in kp:
        return None
    stops: List[StopInfo] = route["stops"]  # type: ignore[assignment]
    bidir = bool(route["bidirectional"])

    best_span: Optional[Tuple[int, int, str]] = None
    for i in kp[start_key]:
        for j in kp[end_key]:
            if i == j:
                continue
            if i < j:
                span = j - i
                if best_span is None or span < abs(best_span[1] - best_span[0]):
                    best_span = (i, j, "Forward")
            elif bidir:
                span = i - j
                if best_span is None or span < abs(best_span[1] - best_span[0]):
                    best_span = (i, j, "Reverse")

    if best_span is None:
        return None
    i, j, direction = best_span
    segment = stops[i : j + 1] if i < j else list(reversed(stops[j : i + 1]))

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
        data_category=str(route["data_category"]),
        operating_status=str(route["operating_status"]),
        source_url=str(route["source_url"]),
        date_imported=str(route["date_imported"]),
        last_verified_date=str(route["last_verified_date"]),
    )


def _resolve_endpoint_keys(routes: Dict[str, Dict[str, object]], name: str) -> Set[str]:
    """Match an endpoint by exact lowercase name or normalized display name across loaded routes."""
    target_low = name.strip().lower()
    target_norm = normalize_text(name)
    exact_keys: Set[str] = set()
    norm_keys: Set[str] = set()
    for r in routes.values():
        for s in r["stops"]:  # type: ignore[union-attr]
            if s.stop_name.strip().lower() == target_low:
                exact_keys.add(_node_key(s))
            elif normalize_text(s.stop_name) == target_norm:
                norm_keys.add(_node_key(s))
    return exact_keys if exact_keys else norm_keys


def _build_walk_lookup(
    walking_transfers: Optional[Sequence[Dict[str, object]]],
    valid_keys: Set[str],
) -> Dict[str, List[Tuple[str, WalkingTransfer]]]:
    """Index verified walking transfers keyed strictly by stop_id."""
    adj: Dict[str, List[Tuple[str, WalkingTransfer]]] = {}
    if not walking_transfers:
        return adj
    for row in walking_transfers:
        status = str(row.get("verification_status", "") or "")
        if status not in {"Independently verified", "Verified walking", "Pedestrian-verified"}:
            continue
        f_id = _safe_int(row.get("from_stop_id"))
        t_id = _safe_int(row.get("to_stop_id"))
        if f_id is None or t_id is None or f_id == t_id:
            continue
        fk, tk = f"id:{f_id}", f"id:{t_id}"
        if fk not in valid_keys or tk not in valid_keys:
            continue
        wt = WalkingTransfer(
            from_stop=str(row.get("from_name", "")),
            to_stop=str(row.get("to_name", "")),
            distance_meters=float(row.get("distance_meters", 0.0) or 0.0),
            note=str(row.get("walking_note", "")),
            from_stop_id=f_id,
            to_stop_id=t_id,
        )
        adj.setdefault(fk, []).append((tk, wt))
    return adj


def _format_plain_steps(
    legs: List[RouteLeg],
    walking_transfers: List[Optional[WalkingTransfer]],
) -> List[str]:
    """Generate clear beginner-friendly step-by-step instructions."""
    steps: List[str] = []
    step_no = 1
    for idx, leg in enumerate(legs):
        sw = "stop" if leg.stops_traveled == 1 else "stops"
        if idx == 0:
            steps.append(
                f"{step_no}. Go to {leg.boarding_stop} and board {leg.vehicle_type} {leg.route_code} ({leg.route_name})."
            )
            step_no += 1
        else:
            walk = walking_transfers[idx - 1] if idx - 1 < len(walking_transfers) else None
            if walk is not None:
                steps.append(
                    f"{step_no}. Walk ~{walk.distance_meters:.0f} m from {walk.from_stop} to {walk.to_stop} and board {leg.vehicle_type} {leg.route_code} ({leg.route_name})."
                )
            else:
                steps.append(
                    f"{step_no}. Transfer at {leg.boarding_stop} to {leg.vehicle_type} {leg.route_code} ({leg.route_name})."
                )
            step_no += 1
        steps.append(f"{step_no}. Stay on board for {leg.stops_traveled} {sw} and get off at {leg.dropoff_stop}.")
        step_no += 1

    if any(leg.is_demo for leg in legs):
        steps.append("Note: This journey uses DEMO DATA, NOT VERIFIED.")
    elif any("inactive" in leg.operating_status.lower() for leg in legs):
        steps.append("Caution: One or more routes are listed as Inactive by the authority; confirm before travel.")
    elif any(leg.data_category == "Unverified" for leg in legs):
        steps.append("Note: Includes Unverified 2024 dataset records; confirm active operations locally.")
    return steps


def _make_journey(
    legs: List[RouteLeg],
    walking_transfers: List[Optional[WalkingTransfer]],
) -> JourneyOption:
    t_stops = [legs[i].dropoff_stop for i in range(len(legs) - 1)]
    return JourneyOption(
        origin=legs[0].boarding_stop,
        destination=legs[-1].dropoff_stop,
        legs=legs,
        transfer_stop=t_stops[0] if t_stops else None,
        transfer_stops=t_stops,
        walking_transfers=walking_transfers,
        plain_steps=_format_plain_steps(legs, walking_transfers),
        estimated_time_min=None,
    )


def _rank_key(j: JourneyOption) -> Tuple[object, ...]:
    """Rank active, verified, fewer-transfer, fewer-hop journeys first."""
    cat_rank = 0 if j.verification_label == "Independently verified" else (1 if j.verification_label == "Source-published" else (2 if j.verification_label == "Unverified" else 3))
    walk_dist = sum(w.distance_meters for w in j.walking_transfers if w is not None)
    return (
        j.transfer_count,
        1 if j.has_inactive_route else 0,
        1 if j.has_demo_data else 0,
        j.total_hops,
        round(walk_dist, 1),
        cat_rank,
        tuple(leg.route_code for leg in j.legs),
    )


def find_routes(
    routes_df: pd.DataFrame,
    origin: str,
    destination: str,
    vehicle_types: Optional[Sequence[str]] = None,
    max_results: int = 8,
    max_transfers: int = 2,
    walking_transfers: Optional[Sequence[Dict[str, object]]] = None,
    include_demo: bool = True,
) -> List[JourneyOption]:
    """Find direct (0), 1-transfer, and 2-transfer routes strictly via shared stop IDs or verified walking transfers."""
    origin_clean = (origin or "").strip()
    dest_clean = (destination or "").strip()
    if not origin_clean or not dest_clean or origin_clean.lower() == dest_clean.lower():
        return []

    routes = _build_route_records(routes_df, vehicle_types=vehicle_types, include_demo=include_demo)
    if not routes:
        return []

    origin_keys = _resolve_endpoint_keys(routes, origin_clean)
    dest_keys = _resolve_endpoint_keys(routes, dest_clean)
    if not origin_keys or not dest_keys or origin_keys == dest_keys:
        return []

    # Adjacency index: stop_key -> list of route_codes touching that stop
    stop_to_routes: Dict[str, List[str]] = {}
    for rc, r in routes.items():
        for sk in r["key_positions"].keys():  # type: ignore[union-attr]
            stop_to_routes.setdefault(sk, []).append(rc)
    walk_adj = _build_walk_lookup(walking_transfers, set(stop_to_routes.keys()))

    def reachable_from(rc: str, start_key: str) -> List[Tuple[str, int]]:
        """Return (end_key, hops) reachable forward (or reverse if bidirectional) on route rc."""
        r = routes[rc]
        stops: List[StopInfo] = r["stops"]  # type: ignore[assignment]
        kp: Dict[str, List[int]] = r["key_positions"]  # type: ignore[assignment]
        if start_key not in kp:
            return []
        bidir = bool(r["bidirectional"])
        best: Dict[str, int] = {}
        for i in kp[start_key]:
            for j in range(i + 1, len(stops)):
                sk = _node_key(stops[j])
                if sk != start_key:
                    d = j - i
                    if sk not in best or d < best[sk]:
                        best[sk] = d
            if bidir:
                for j in range(0, i):
                    sk = _node_key(stops[j])
                    if sk != start_key:
                        d = i - j
                        if sk not in best or d < best[sk]:
                            best[sk] = d
        return list(best.items())

    seen_sigs: Set[Tuple[object, ...]] = set()
    direct_results: List[JourneyOption] = []
    one_tr_results: List[JourneyOption] = []
    two_tr_results: List[JourneyOption] = []

    # 1. Direct routes (0 transfers)
    for ok in origin_keys:
        for rc in stop_to_routes.get(ok, []):
            for dk in dest_keys:
                leg = _slice_leg_by_keys(routes[rc], ok, dk)
                if leg is not None:
                    sig = (rc, ok, dk)
                    if sig not in seen_sigs:
                        seen_sigs.add(sig)
                        direct_results.append(_make_journey([leg], []))

    # Fast pre-index of routes reaching destination for pruning 1-transfer and 2-transfer searches
    dest_routes_map: Dict[str, Set[str]] = {}
    for dk in dest_keys:
        for rc in stop_to_routes.get(dk, []):
            dest_routes_map.setdefault(rc, set()).add(dk)

    # 2. One-transfer routes (1 transfer, shared stop_id OR verified walking transfer)
    if max_transfers >= 1:
        for ok in origin_keys:
            for r1 in stop_to_routes.get(ok, []):
                for mid_key, _ in reachable_from(r1, ok):
                    if mid_key in dest_keys:
                        continue
                    transfer_entries: List[Tuple[str, Optional[WalkingTransfer]]] = [(mid_key, None)]
                    transfer_entries.extend(walk_adj.get(mid_key, []))

                    for board2_key, walk1 in transfer_entries:
                        if board2_key in origin_keys or board2_key in dest_keys:
                            continue
                        for r2 in stop_to_routes.get(board2_key, []):
                            if r2 == r1 or r2 not in dest_routes_map:
                                continue
                            for dk in dest_routes_map[r2]:
                                leg2 = _slice_leg_by_keys(routes[r2], board2_key, dk)
                                if leg2 is None:
                                    continue
                                leg1 = _slice_leg_by_keys(routes[r1], ok, mid_key)
                                if leg1 is None:
                                    continue
                                sig = (r1, mid_key, board2_key, r2)
                                if sig in seen_sigs:
                                    continue
                                seen_sigs.add(sig)
                                one_tr_results.append(_make_journey([leg1, leg2], [walk1]))

    # 3. Two-transfer routes (only computed when needed or fewer than max_results direct/1-transfer found)
    if max_transfers >= 2 and (len(direct_results) + len(one_tr_results)) < max_results:
        # Build quick map: stop_key -> list of (r3_code, dk) that can reach destination directly
        board_to_r3: Dict[str, List[Tuple[str, str, int]]] = {}
        for r3, dks in dest_routes_map.items():
            for dk in dks:
                stops3: List[StopInfo] = routes[r3]["stops"]  # type: ignore[assignment]
                kp3: Dict[str, List[int]] = routes[r3]["key_positions"]  # type: ignore[assignment]
                bidir3 = bool(routes[r3]["bidirectional"])
                for j in kp3[dk]:
                    for i in range(0, j):
                        sk = _node_key(stops3[i])
                        if sk != dk:
                            board_to_r3.setdefault(sk, []).append((r3, dk, j - i))
                    if bidir3:
                        for i in range(j + 1, len(stops3)):
                            sk = _node_key(stops3[i])
                            if sk != dk:
                                board_to_r3.setdefault(sk, []).append((r3, dk, i - j))

        # Keep only shortest leg per (board_key, r3)
        pruned_r3: Dict[str, List[Tuple[str, str]]] = {}
        for sk, lst in board_to_r3.items():
            best_per_r3: Dict[str, Tuple[int, str]] = {}
            for r3, dk, hops in lst:
                if r3 not in best_per_r3 or hops < best_per_r3[r3][0]:
                    best_per_r3[r3] = (hops, dk)
            pruned_r3[sk] = [(r3, dk) for r3, (_, dk) in best_per_r3.items()]

        best_two_candidates: List[Tuple[int, str, str, str, Optional[WalkingTransfer], str, str, Optional[WalkingTransfer], str, str]] = []
        # For speed, track minimum hops reaching each (mid1_key, r1) -> keep best 45 first hops
        first_legs_info: Dict[str, Tuple[int, str, str]] = {}
        for ok in origin_keys:
            for r1 in stop_to_routes.get(ok, []):
                for mid1, h1 in reachable_from(r1, ok):
                    if mid1 in dest_keys:
                        continue
                    prev = first_legs_info.get(mid1)
                    if prev is None or h1 < prev[0]:
                        first_legs_info[mid1] = (h1, ok, r1)

        # Keep top closest/best intermediate hubs for r1 -> r2 -> r3 expansion (bounded < 50ms)
        top_mid1 = sorted(first_legs_info.items(), key=lambda kv: kv[1][0])[:120]
        seen_2tr_routes: Set[Tuple[str, str, str]] = set()
        for mid1, (h1, ok, r1) in top_mid1:
            t1_entries: List[Tuple[str, Optional[WalkingTransfer]]] = [(mid1, None)]
            t1_entries.extend(walk_adj.get(mid1, [])[:2])
            for b2, w1 in t1_entries:
                if b2 in origin_keys or b2 in dest_keys:
                    continue
                for r2 in stop_to_routes.get(b2, []):
                    if r2 == r1:
                        continue
                    for mid2, h2 in reachable_from(r2, b2):
                        if mid2 in origin_keys or mid2 in dest_keys or mid2 == mid1 or mid2 == b2:
                            continue
                        if mid2 not in pruned_r3:
                            continue
                        for r3, dk in pruned_r3[mid2]:
                            if r3 in (r1, r2):
                                continue
                            route_triple = (r1, r2, r3)
                            if route_triple in seen_2tr_routes:
                                continue
                            seen_2tr_routes.add(route_triple)
                            best_two_candidates.append((h1 + h2, ok, r1, mid1, w1, b2, r2, None, mid2, f"{r3}|{dk}"))
                            if len(best_two_candidates) >= 60:
                                break
                        if len(best_two_candidates) >= 60:
                            break
                    if len(best_two_candidates) >= 60:
                        break
                if len(best_two_candidates) >= 60:
                    break
            if len(best_two_candidates) >= 60:
                break

        best_two_candidates.sort(key=lambda x: x[0])
        for _, ok, r1, mid1, w1, b2, r2, w2, mid2, r3_dk in best_two_candidates:
            r3, dk = r3_dk.split("|", 1)
            l1 = _slice_leg_by_keys(routes[r1], ok, mid1)
            l2 = _slice_leg_by_keys(routes[r2], b2, mid2)
            l3 = _slice_leg_by_keys(routes[r3], mid2, dk)
            if l1 and l2 and l3:
                two_tr_results.append(_make_journey([l1, l2, l3], [w1, w2]))
                if len(two_tr_results) >= max_results:
                    break

    all_journeys = direct_results + one_tr_results + two_tr_results
    all_journeys.sort(key=_rank_key)

    # Deduplicate journeys with identical route sequence and origin/dest
    deduped: List[JourneyOption] = []
    seen_combo: Set[Tuple[str, ...]] = set()
    for j in all_journeys:
        combo = tuple(leg.route_code for leg in j.legs)
        if combo in seen_combo:
            continue
        seen_combo.add(combo)
        deduped.append(j)
        if len(deduped) >= max_results:
            break
    return deduped


def extract_origin_destination(text: str, known_stops: Sequence[str]) -> Tuple[Optional[str], Optional[str]]:
    """Backward-compatible helper returning (origin, destination) only when unambiguously resolved."""
    catalog = [{"id": i, "canonical_name": name, "area_name": ""} for i, name in enumerate(known_stops, start=1)]
    res_o, res_d = extract_and_resolve_trip(text, catalog)
    orig = res_o.matched_stop.stop_name if (res_o and res_o.status == "resolved" and res_o.matched_stop) else None
    dest = res_d.matched_stop.stop_name if (res_d and res_d.status == "resolved" and res_d.matched_stop) else None
    return orig, dest
