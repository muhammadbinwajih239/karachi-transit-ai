"""Idempotent importers for Habib University Zenodo (13951512) and SMTA official Karachi routes."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from src.config import DB_PATH, SMTA_DIR, ZENODO_DIR
from src.database import (
    _connect,
    _ensure_data_source_conn,
    _migrate_schema,
    _now_iso,
    _upsert_stop_conn,
    build_verified_walking_transfers,
)
from src.stop_matcher import (
    canonical_stop_key,
    format_display_stop_name,
    normalize_text,
)

# Karachi bounding box for sanity validation of extracted GPS coordinates
KARACHI_LAT_MIN, KARACHI_LAT_MAX = 24.60, 25.35
KARACHI_LON_MIN, KARACHI_LON_MAX = 66.60, 67.55


def _classify_zenodo_vehicle(bus_name: str) -> Tuple[str, str]:
    """Map a Zenodo bus_name to (vehicle_type, note) honestly without guessing minibuses."""
    bn = bus_name.strip()
    low = bn.lower()
    if low in ("greenline_bus", "orange_line"):
        return "BRT", "BRT corridor from 2024 Habib University dataset."
    if "coach" in low:
        return "Coach", "Named coach fleet from 2024 Habib University dataset."
    if low.startswith("ev-"):
        return "EV Bus", "Electric bus route from 2024 Habib University dataset."
    if low == "pink_bus":
        return "Pink Bus", "Pink Bus branch from 2024 Habib University dataset."
    if low.startswith("route-"):
        return "People's Bus", "People's Bus route from 2024 Habib University dataset."
    return (
        "Bus",
        "Dataset groups city buses and minibuses together without a per-route type column.",
    )


def _split_contiguous_chains(edges_df: pd.DataFrame) -> List[List[str]]:
    """Convert ordered directed edges into contiguous stop sequences without creating jump edges."""
    chains: List[List[str]] = []
    current_chain: List[str] = []

    for _, row in edges_df.iterrows():
        s1 = str(row["stop1"]).strip()
        s2 = str(row["stop2"]).strip()
        if not s1 or not s2 or s1 == s2:
            continue
        if not current_chain:
            current_chain = [s1, s2]
        elif current_chain[-1] == s1:
            current_chain.append(s2)
        else:
            chains.append(current_chain)
            current_chain = [s1, s2]

    if current_chain:
        chains.append(current_chain)
    return chains


def import_zenodo_dataset(
    zenodo_dir: Path = ZENODO_DIR,
    db_path: Path = DB_PATH,
) -> Dict[str, object]:
    """Idempotently import Habib University Karachi Bus Network (DOI 10.5281/zenodo.13951512, CC BY 4.0)."""
    nodes_path = zenodo_dir / "karachi_bus_network_node_data.csv"
    edges_path = zenodo_dir / "karachi_bus_network_edge_list.csv"
    meta_path = zenodo_dir / "record_metadata.json"

    if not nodes_path.exists() or not edges_path.exists():
        raise FileNotFoundError(f"Zenodo CSV files not found in {zenodo_dir}")

    pub_date = "2024-10-18"
    doi = "10.5281/zenodo.13951512"
    license_id = "CC BY 4.0"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        pub_date = str(meta.get("metadata", {}).get("publication_date", pub_date))
        doi = str(meta.get("doi", doi))
        lic = meta.get("metadata", {}).get("license", {})
        if isinstance(lic, dict) and lic.get("id"):
            license_id = lic["id"].upper().replace("-", " ")

    nodes_df = pd.read_csv(nodes_path)
    edges_df = pd.read_csv(edges_path)

    # Validate node coordinates
    node_lookup: Dict[str, Tuple[Optional[float], Optional[float], str]] = {}
    invalid_coords = 0
    for _, nrow in nodes_df.iterrows():
        raw_name = str(nrow["node"]).strip()
        try:
            lat = float(nrow["latit"])
            lon = float(nrow["long"])
        except (TypeError, ValueError):
            invalid_coords += 1
            node_lookup[raw_name] = (None, None, "missing")
            continue
        if KARACHI_LAT_MIN <= lat <= KARACHI_LAT_MAX and KARACHI_LON_MIN <= lon <= KARACHI_LON_MAX:
            node_lookup[raw_name] = (lat, lon, "google_maps_extracted_2024")
        else:
            invalid_coords += 1
            node_lookup[raw_name] = (None, None, "out_of_bounds_rejected")

    now = _now_iso()
    routes_imported = 0
    route_variants_created = 0
    stop_links_created = 0
    unique_stop_ids = set()
    by_vehicle: Dict[str, int] = {}

    with _connect(db_path) as conn:
        _migrate_schema(conn)
        src_id = _ensure_data_source_conn(
            conn,
            source_key="zenodo_13951512",
            name="Karachi Bus Network (Habib University, 2024)",
            publisher="Data Research (DAR) Lab Pakistan, Habib University — Pasta, Khan & Aslam",
            url="https://zenodo.org/records/13951512",
            doi=doi,
            license=license_id,
            publication_date=pub_date,
            attribution_text=(
                "Pasta, M. Q., Khan, M. R., & Aslam, F. (2024). Karachi Bus Network. "
                "Habib University / Zenodo. DOI: 10.5281/zenodo.13951512 (CC BY 4.0). "
                "Compiled from Travel Culture & HamariWeb with Google Maps coordinates."
            ),
            notes="2024 academic dataset; records are NOT guaranteed current operations and are labeled Unverified.",
        )

        # Upsert all 572 validated stops first
        raw_to_stop_id: Dict[str, int] = {}
        for raw_name, (lat, lon, acc) in node_lookup.items():
            display_name = format_display_stop_name(raw_name)
            s_key = canonical_stop_key(raw_name)
            sid = _upsert_stop_conn(
                conn,
                stop_key=s_key,
                canonical_name=display_name,
                area_name="",
                latitude=lat,
                longitude=lon,
                coordinate_accuracy=acc,
                source_id=src_id,
                verification_status="Unverified",
                notes=f"Raw Zenodo node: {raw_name}",
                register_aliases=True,
            )
            raw_to_stop_id[raw_name] = sid
            # Also register raw underscore form normalized as an alias
            conn.execute(
                "INSERT OR IGNORE INTO stop_aliases (stop_id, alias_text, alias_norm, language, is_ambiguous, source) VALUES (?, ?, ?, 'en', 0, 'zenodo_raw')",
                (sid, raw_name.replace("_", " "), normalize_text(raw_name)),
            )

        # Process each bus_name preserving CSV order and splitting disconnected branches cleanly
        for bus_name, grp in edges_df.groupby("bus_name", sort=False):
            bus_raw = str(bus_name).strip()
            chains = _split_contiguous_chains(grp)
            vtype, type_note = _classify_zenodo_vehicle(bus_raw)

            for chain_idx, chain in enumerate(chains, start=1):
                if len(chain) < 2:
                    continue
                if len(chains) == 1:
                    route_code = f"ZEN-{re.sub(r'[^A-Za-z0-9-]+', '_', bus_raw).strip('_').upper()}"
                    pretty_num = bus_raw.replace("_", " ").replace(" - ", "-")
                    variant_label = ""
                else:
                    route_code = f"ZEN-{re.sub(r'[^A-Za-z0-9-]+', '_', bus_raw).strip('_').upper()}-B{chain_idx}"
                    pretty_num = f"{bus_raw.replace('_', ' ')} (Branch {chain_idx})"
                    variant_label = f"Branch {chain_idx} of {len(chains)}"

                start_display = format_display_stop_name(chain[0])
                end_display = format_display_stop_name(chain[-1])
                route_name = f"{pretty_num} ({start_display} → {end_display})"
                start_sid = raw_to_stop_id.get(chain[0])
                end_sid = raw_to_stop_id.get(chain[-1])

                existing = conn.execute("SELECT id FROM routes WHERE route_code = ?", (route_code,)).fetchone()
                if existing:
                    route_id = int(existing["id"])
                    conn.execute(
                        """
                        UPDATE routes
                        SET route_number = ?, route_name = ?, vehicle_type = ?,
                            start_stop_id = ?, end_stop_id = ?, bidirectional = 1,
                            direction = 'Bidirectional (inferred from corridor)',
                            operating_status = 'Unverified (2024 dataset)',
                            source_id = ?, source_name = ?, source_url = ?,
                            source_publication_date = ?, is_demo = 0,
                            data_category = 'Unverified',
                            verification_status = 'Unverified (Zenodo 2024)',
                            variant_label = ?, notes = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            pretty_num,
                            route_name,
                            vtype,
                            start_sid,
                            end_sid,
                            src_id,
                            "Habib University Zenodo (CC BY 4.0)",
                            "https://zenodo.org/records/13951512",
                            pub_date,
                            variant_label,
                            type_note,
                            now,
                            route_id,
                        ),
                    )
                    conn.execute("DELETE FROM route_stops WHERE route_id = ?", (route_id,))
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO routes (
                            route_code, route_number, route_name, vehicle_type,
                            start_stop_id, end_stop_id, bidirectional, direction,
                            operating_status, fare_pkr, fare_verified, fare_note,
                            is_demo, data_category, verification_status,
                            source_id, source_name, source_url, source_publication_date,
                            date_imported, variant_label, notes, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, NULL, 0, ?, 0, 'Unverified', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            route_code,
                            pretty_num,
                            route_name,
                            vtype,
                            start_sid,
                            end_sid,
                            "Bidirectional (inferred from corridor)",
                            "Unverified (2024 dataset)",
                            "No verified fare included in Zenodo 13951512 dataset.",
                            "Unverified (Zenodo 2024)",
                            src_id,
                            "Habib University Zenodo (CC BY 4.0)",
                            "https://zenodo.org/records/13951512",
                            pub_date,
                            now,
                            variant_label,
                            type_note,
                            now,
                        ),
                    )
                    route_id = int(cur.lastrowid)

                conn.execute(
                    """
                    INSERT INTO route_variants (route_id, variant_code, direction, start_stop_id, end_stop_id, operating_status)
                    VALUES (?, ?, 'Bidirectional', ?, ?, 'Unverified (2024 dataset)')
                    ON CONFLICT(route_id, variant_code) DO UPDATE SET
                        start_stop_id = excluded.start_stop_id,
                        end_stop_id = excluded.end_stop_id
                    """,
                    (route_id, f"branch_{chain_idx}", start_sid, end_sid),
                )
                variant_id = int(
                    conn.execute(
                        "SELECT id FROM route_variants WHERE route_id = ? AND variant_code = ?",
                        (route_id, f"branch_{chain_idx}"),
                    ).fetchone()["id"]
                )
                route_variants_created += 1

                for order_idx, raw_stop in enumerate(chain, start=1):
                    sid = raw_to_stop_id.get(raw_stop)
                    lat, lon, _ = node_lookup.get(raw_stop, (None, None, "missing"))
                    conn.execute(
                        """
                        INSERT INTO route_stops (
                            route_id, stop_order, stop_name, area_name, latitude, longitude, stop_id, variant_id
                        ) VALUES (?, ?, ?, '', ?, ?, ?, ?)
                        """,
                        (
                            route_id,
                            order_idx,
                            format_display_stop_name(raw_stop),
                            lat,
                            lon,
                            sid,
                            variant_id,
                        ),
                    )
                    stop_links_created += 1
                    if sid is not None:
                        unique_stop_ids.add(sid)

                routes_imported += 1
                by_vehicle[vtype] = by_vehicle.get(vtype, 0) + 1

        conn.execute(
            """
            INSERT INTO verification_history (entity_type, entity_id, old_status, new_status, changed_by, evidence_note, changed_at)
            VALUES ('dataset', 'zenodo_13951512', '', 'Unverified (2024 CC BY 4.0)', 'importer', ?, ?)
            """,
            (f"Imported {routes_imported} route sequences, {len(unique_stop_ids)} stops ({invalid_coords} rejected coords).", now),
        )

    return {
        "source": "Habib University Zenodo (13951512)",
        "doi": doi,
        "license": license_id,
        "routes_imported": routes_imported,
        "variants_created": route_variants_created,
        "unique_stops_linked": len(unique_stop_ids),
        "total_stop_rows": stop_links_created,
        "invalid_coords_rejected": invalid_coords,
        "by_vehicle_type": by_vehicle,
    }


def _strip_html(fragment: str) -> str:
    txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fragment, flags=re.I | re.S)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = txt.replace("&amp;", "&").replace("&nbsp;", " ").replace("&#039;", "'").replace("&rsquo;", "'")
    return re.sub(r"\s+", " ", txt).strip()


def _parse_smta_route_html(html_text: str, route_id_num: int) -> Optional[Dict[str, object]]:
    """Extract structured route metadata and ordered stop names from an official SMTA page."""
    main_m = re.search(r"<main[^>]*>(.*?)</main>", html_text, re.I | re.S)
    body = main_m.group(1) if main_m else html_text
    txt = _strip_html(body)

    code_m = re.search(r"Route Code\s+(.*?)\s+City\s+(.*?)\s+Status\s+(.*?)\s+Back to route map", txt)
    if not code_m:
        return None
    route_code_label = code_m.group(1).strip()
    city = code_m.group(2).strip()
    status = code_m.group(3).strip()
    if city.lower() != "karachi":
        return None

    net_m = re.search(r"Network\s+(.*?)\s+Route Path", txt)
    network = net_m.group(1).strip() if net_m else "People's Bus Service"
    dist_m = re.search(r"Distance\s+([0-9.]+)\s*KM", txt, re.I)
    distance_km = float(dist_m.group(1)) if dist_m else None

    sec_m = re.search(r"Stops and areas covered(.*?)Route at a Glance", body, re.I | re.S)
    raw_items: List[str] = []
    if sec_m:
        items = re.findall(r"<li[^>]*>(.*?)</li>|<span[^>]*>\s*([^<]+?)\s*</span>", sec_m.group(1), re.I | re.S)
        raw_items = [_strip_html(a or b) for a, b in items if _strip_html(a or b)]

    ordered_stops: List[str] = []
    start_endpoint = ""
    end_endpoint = ""
    for item in raw_items:
        # Remove leading step numbers like "1 ", "12 "
        cleaned = re.sub(r"^\d+\s+", "", item).strip().rstrip(".")
        if not cleaned:
            continue
        # Handle first item pattern: "<Start> to <End> via <First Intermediate Stop>"
        m_via = re.match(r"^(.*?)\s+to\s+(.*?)\s+via\s+(.*)$", cleaned, re.I)
        if m_via and not ordered_stops:
            start_endpoint = m_via.group(1).strip()
            end_endpoint = m_via.group(2).strip()
            first_via = m_via.group(3).strip()
            if start_endpoint:
                ordered_stops.append(start_endpoint)
            if first_via and first_via.lower() != start_endpoint.lower():
                ordered_stops.append(first_via)
            continue
        ordered_stops.append(cleaned)

    # Append end_endpoint if SMTA didn't repeat it as the final list item
    if end_endpoint and ordered_stops and normalize_text(ordered_stops[-1]) != normalize_text(end_endpoint):
        # Only append if not clearly already the final stop (substring match check)
        if normalize_text(end_endpoint) not in normalize_text(ordered_stops[-1]):
            ordered_stops.append(end_endpoint)

    # Deduplicate consecutive identical stops
    deduped: List[str] = []
    for st_name in ordered_stops:
        if not deduped or normalize_text(deduped[-1]) != normalize_text(st_name):
            deduped.append(st_name)

    if len(deduped) < 2:
        return None

    # Map network -> standard vehicle category
    net_low = network.lower()
    if "pink" in net_low:
        vtype = "Pink Bus"
    elif "ev" in net_low:
        vtype = "EV Bus"
    elif "double" in net_low:
        vtype = "Double Decker"
    else:
        vtype = "People's Bus"

    slug = re.sub(r"[^A-Za-z0-9]+", "-", route_code_label).strip("-").upper()
    return {
        "smta_id": route_id_num,
        "route_code": f"SMTA-{slug}",
        "route_number": route_code_label,
        "vehicle_type": vtype,
        "network": network,
        "operating_status": f"{status} (per SMTA)",
        "distance_km": distance_km,
        "stops": deduped,
        "start_stop": start_endpoint or deduped[0],
        "end_stop": end_endpoint or deduped[-1],
        "source_url": f"https://www.smta.gos.pk/routes/{route_id_num}",
    }


def import_smta_dataset(
    smta_dir: Path = SMTA_DIR,
    db_path: Path = DB_PATH,
) -> Dict[str, object]:
    """Idempotently import official Karachi routes downloaded from smta.gos.pk.

    Links stops to existing Zenodo coordinates ONLY on exact normalized match or exact
    unambiguous alias — NEVER invents fake GPS coordinates.
    """
    routes_dir = smta_dir / "routes"
    if not routes_dir.exists():
        raise FileNotFoundError(f"SMTA route pages not found in {routes_dir}")

    now = _now_iso()
    routes_imported = 0
    skipped_non_karachi = 0
    stops_matched_coords = 0
    stops_missing_coords = 0
    by_vehicle: Dict[str, int] = {}

    with _connect(db_path) as conn:
        _migrate_schema(conn)
        src_id = _ensure_data_source_conn(
            conn,
            source_key="smta_official",
            name="Sindh Mass Transit Authority (Official Route Directory)",
            publisher="Sindh Mass Transit Authority, Government of Sindh",
            url="https://www.smta.gos.pk/route-map",
            doi="",
            license="Official Government Public Directory (attributed with source URLs)",
            publication_date="",
            attribution_text=(
                "Official Karachi route directory published by Sindh Mass Transit Authority "
                "(https://www.smta.gos.pk/route-map). Source-published; not independently ground-verified today."
            ),
            notes="SMTA pages publish stop names, distance, and Active/Inactive status without GPS coordinates.",
        )

        # Build strict normalized lookup of EXISTING geocoded stops (from Zenodo) for safe matching
        existing_by_norm: Dict[str, List[Tuple[int, str, Optional[float], Optional[float]]]] = {}
        for row in conn.execute(
            "SELECT id, canonical_name, latitude, longitude FROM stops WHERE stop_key NOT LIKE 'demo_%'"
        ).fetchall():
            n = normalize_text(row["canonical_name"])
            existing_by_norm.setdefault(n, []).append((int(row["id"]), str(row["canonical_name"]), row["latitude"], row["longitude"]))

        # Include exact unambiguous aliases too (only where alias maps to exactly 1 stop!)
        alias_groups: Dict[str, set] = {}
        for row in conn.execute(
            """
            SELECT a.alias_norm, st.id
            FROM stop_aliases a
            INNER JOIN stops st ON st.id = a.stop_id
            WHERE st.stop_key NOT LIKE 'demo_%' AND a.is_ambiguous = 0
            """
        ).fetchall():
            alias_groups.setdefault(str(row["alias_norm"]), set()).add(int(row["id"]))

        stop_by_id = {
            int(r["id"]): (int(r["id"]), str(r["canonical_name"]), r["latitude"], r["longitude"])
            for r in conn.execute("SELECT id, canonical_name, latitude, longitude FROM stops WHERE stop_key NOT LIKE 'demo_%'").fetchall()
        }

        for html_file in sorted(routes_dir.glob("route_*.html"), key=lambda p: int(re.search(r"\d+", p.stem).group(0))):
            rid_num = int(re.search(r"\d+", html_file.stem).group(0))
            parsed = _parse_smta_route_html(html_file.read_text(encoding="utf-8", errors="replace"), rid_num)
            if parsed is None:
                skipped_non_karachi += 1
                continue

            stop_ids_in_order: List[Tuple[int, str, Optional[float], Optional[float]]] = []
            for raw_stop in parsed["stops"]:  # type: ignore[union-attr]
                norm = normalize_text(raw_stop)
                matched: Optional[Tuple[int, str, Optional[float], Optional[float]]] = None

                # Exact normalized canonical match (only if unique!)
                if norm in existing_by_norm and len(existing_by_norm[norm]) == 1:
                    matched = existing_by_norm[norm][0]
                elif norm in alias_groups and len(alias_groups[norm]) == 1:
                    only_id = next(iter(alias_groups[norm]))
                    matched = stop_by_id.get(only_id)

                if matched is not None:
                    stop_ids_in_order.append(matched)
                    if matched[2] is not None and matched[3] is not None:
                        stops_matched_coords += 1
                    else:
                        stops_missing_coords += 1
                else:
                    # Keep distinct SMTA stop with NULL coordinates — NEVER invent fake coords!
                    s_key = canonical_stop_key(raw_stop)
                    sid = _upsert_stop_conn(
                        conn,
                        stop_key=s_key,
                        canonical_name=raw_stop,
                        area_name="",
                        latitude=None,
                        longitude=None,
                        coordinate_accuracy="missing",
                        source_id=src_id,
                        verification_status="Source-published",
                        notes="Official SMTA stop name; GPS coordinates not published on SMTA page.",
                        register_aliases=True,
                    )
                    item = (sid, raw_stop, None, None)
                    existing_by_norm.setdefault(norm, []).append(item)
                    stop_by_id[sid] = item
                    stop_ids_in_order.append(item)
                    stops_missing_coords += 1

            route_code = str(parsed["route_code"])
            route_name = f"{parsed['network']} {parsed['route_number']} ({parsed['start_stop']} → {parsed['end_stop']})"
            start_sid = stop_ids_in_order[0][0]
            end_sid = stop_ids_in_order[-1][0]

            existing = conn.execute("SELECT id FROM routes WHERE route_code = ?", (route_code,)).fetchone()
            if existing:
                route_id = int(existing["id"])
                conn.execute(
                    """
                    UPDATE routes
                    SET route_number = ?, route_name = ?, vehicle_type = ?,
                        start_stop_id = ?, end_stop_id = ?, bidirectional = 1,
                        direction = 'Bidirectional (official corridor)',
                        operating_status = ?, distance_km = ?,
                        source_id = ?, source_name = ?, source_url = ?,
                        is_demo = 0, data_category = 'Source-published',
                        verification_status = ?, notes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        parsed["route_number"],
                        route_name,
                        parsed["vehicle_type"],
                        start_sid,
                        end_sid,
                        parsed["operating_status"],
                        parsed["distance_km"],
                        src_id,
                        "Sindh Mass Transit Authority (smta.gos.pk)",
                        parsed["source_url"],
                        f"Source-published ({parsed['operating_status']})",
                        "Authority-published stop list; GPS coordinates matched from Zenodo where unambiguous, otherwise left blank.",
                        now,
                        route_id,
                    ),
                )
                conn.execute("DELETE FROM route_stops WHERE route_id = ?", (route_id,))
            else:
                cur = conn.execute(
                    """
                    INSERT INTO routes (
                        route_code, route_number, route_name, vehicle_type,
                        start_stop_id, end_stop_id, bidirectional, direction,
                        operating_status, distance_km, fare_pkr, fare_verified, fare_note,
                        is_demo, data_category, verification_status,
                        source_id, source_name, source_url, source_publication_date,
                        date_imported, notes, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, NULL, 0, ?, 0, 'Source-published', ?, ?, ?, ?, '', ?, ?, ?)
                    """,
                    (
                        route_code,
                        parsed["route_number"],
                        route_name,
                        parsed["vehicle_type"],
                        start_sid,
                        end_sid,
                        "Bidirectional (official corridor)",
                        parsed["operating_status"],
                        parsed["distance_km"],
                        "Fare not published on SMTA route page.",
                        f"Source-published ({parsed['operating_status']})",
                        src_id,
                        "Sindh Mass Transit Authority (smta.gos.pk)",
                        parsed["source_url"],
                        now,
                        "Authority-published stop list; GPS coordinates matched from Zenodo where unambiguous, otherwise left blank.",
                        now,
                    ),
                )
                route_id = int(cur.lastrowid)

            conn.execute(
                """
                INSERT INTO route_variants (route_id, variant_code, direction, start_stop_id, end_stop_id, operating_status)
                VALUES (?, 'official', 'Bidirectional', ?, ?, ?)
                ON CONFLICT(route_id, variant_code) DO UPDATE SET
                    start_stop_id = excluded.start_stop_id,
                    end_stop_id = excluded.end_stop_id,
                    operating_status = excluded.operating_status
                """,
                (route_id, start_sid, end_sid, parsed["operating_status"]),
            )
            variant_id = int(
                conn.execute(
                    "SELECT id FROM route_variants WHERE route_id = ? AND variant_code = 'official'", (route_id,)
                ).fetchone()["id"]
            )

            for order_idx, (sid, st_name, lat, lon) in enumerate(stop_ids_in_order, start=1):
                conn.execute(
                    """
                    INSERT INTO route_stops (
                        route_id, stop_order, stop_name, area_name, latitude, longitude, stop_id, variant_id
                    ) VALUES (?, ?, ?, '', ?, ?, ?, ?)
                    """,
                    (route_id, order_idx, st_name, lat, lon, sid, variant_id),
                )

            routes_imported += 1
            vt = str(parsed["vehicle_type"])
            by_vehicle[vt] = by_vehicle.get(vt, 0) + 1

        conn.execute(
            """
            INSERT INTO verification_history (entity_type, entity_id, old_status, new_status, changed_by, evidence_note, changed_at)
            VALUES ('dataset', 'smta_official', '', 'Source-published', 'importer', ?, ?)
            """,
            (f"Imported {routes_imported} Karachi routes from smta.gos.pk; skipped {skipped_non_karachi} non-Karachi routes.", now),
        )

    return {
        "source": "Sindh Mass Transit Authority (smta.gos.pk)",
        "url": "https://www.smta.gos.pk/route-map",
        "routes_imported": routes_imported,
        "skipped_non_karachi": skipped_non_karachi,
        "stop_links_with_matched_coords": stops_matched_coords,
        "stop_links_missing_coords": stops_missing_coords,
        "by_vehicle_type": by_vehicle,
    }


def run_all_open_imports(db_path: Path = DB_PATH) -> Dict[str, object]:
    """Import bundled CC BY data and available SMTA pages with explicit omissions."""
    z_report = import_zenodo_dataset(db_path=db_path)
    smta_routes = SMTA_DIR / "routes"
    if smta_routes.exists() and any(smta_routes.glob("route_*.html")):
        s_report = import_smta_dataset(db_path=db_path)
    else:
        s_report = {
            "source": "Sindh Mass Transit Authority (smta.gos.pk)",
            "url": "https://www.smta.gos.pk/route-map",
            "routes_imported": 0,
            "status": "not imported",
            "warning": (
                "No locally supplied route pages were found. The public directory is linked for reference; "
                "its pages were not bundled because a reusable license was not established."
            ),
        }
    walk_links = build_verified_walking_transfers(max_distance_meters=250.0, db_path=db_path)
    return {
        "zenodo": z_report,
        "smta": s_report,
        "walking_transfer_links_created": walk_links,
    }
