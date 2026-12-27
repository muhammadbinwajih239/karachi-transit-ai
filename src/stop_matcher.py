"""Karachi stop-name normalization, alias resolution, Urdu/Roman Urdu parsing, and ambiguity checks."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass
class StopCandidate:
    """Candidate stop returned for disambiguation or fuzzy suggestion."""

    stop_id: Optional[int]
    stop_name: str
    area_name: str = ""
    score: float = 1.0
    reason: str = "exact"


@dataclass
class StopResolution:
    """Structured outcome of resolving a raw user stop phrase."""

    query: str
    status: str  # "resolved", "ambiguous", "not_found"
    matched_stop: Optional[StopCandidate] = None
    candidates: List[StopCandidate] = field(default_factory=list)
    message: str = ""


# Common Karachi spelling variants normalized ONLY for comparison (never mutates canonical stop names)
_TOKEN_EQUIVALENTS: Dict[str, str] = {
    "ch": "chowrangi",
    "chorangi": "chowrangi",
    "chwrngi": "chowrangi",
    "more": "mor",
    "moor": "mor",
    "rd": "road",
    "hosp": "hospital",
    "uni": "university",
    "mkt": "market",
    "bazar": "bazaar",
    "st": "street",
    "sorab": "sohrab",
    "qaidabad": "quaidabad",
    "kokharpar": "khokharapar",
    "suadabad": "saudabad",
    "sadar": "saddar",
    "johar": "jauhar",
    "jauhar": "jauhar",
    "kemari": "keamari",
    "no.": "no",
    "#": "no",
    "lalukhait": "liaquatabad",
}

# Urdu script -> normalized Roman/English phrase map
URDU_PHRASE_MAP: Dict[str, str] = {
    "گلشن اقبال": "gulshan e iqbal",
    "گلشن حدید": "gulshan e hadeed",
    "گلشن بہار": "gulshan e bihar",
    "گلشن": "gulshan",
    "نیپا چورنگی": "nipa chowrangi",
    "نیپا": "nipa",
    "صدر": "saddar",
    "نمائش چورنگی": "numaish chowrangi",
    "نمائش": "numaish",
    "ٹاور": "tower",
    "میری ویدر ٹاور": "merewether tower",
    "کلفٹن": "clifton",
    "ملیر ہالٹ": "malir halt",
    "ملیر": "malir",
    "طارق روڈ": "tariq road",
    "سہراب گوٹھ": "sohrab goth",
    "صفورہ چورنگی": "safoora chowrangi",
    "صفورہ": "safoora",
    "پہلوان گوٹھ": "pehlwan goth",
    "ناظم آباد": "nazimabad",
    "لیاقت آباد": "liaquatabad",
    "جوہر": "jauhar",
    "یونیورسٹی روڈ": "university road",
    "کورنگی": "korangi",
    "حسن اسکوائر": "hassan square",
    "بہادرآباد": "bahadurabad",
    "بہادر آباد": "bahadurabad",
    "قائدآباد": "quaidabad",
    "نارتھ کراچی": "north karachi",
    "نیو کراچی": "new karachi",
    "سرجانی": "surjani",
    "اورنگی": "orangi",
    "کارساز": "karsaz",
    "ڈریگ روڈ": "drigh road",
    "تین تلوار": "teen talwar",
    "دو تلوار": "do talwar",
    "ڈولمن مال": "dolmen mall",
    "سی ویو": "seaview",
    "نرسری": "nursery",
    "گرومندر": "gurumandir",
    "ایف ٹی سی": "ftc",
}

# Roman Urdu filler words trimmed when extracting origin/destination clauses
_ROMAN_URDU_TRAILING_NOISE = re.compile(
    r"\b(jana|jaana|janaa|jaun|jaon|jaunga|jaungi|jaen|jaye|kaise|kesay|kese|konsi|kaunsi|"
    r"bus|route|routes|chinchi|coach|minibus|hai|hain|batao|bataen|bataiye|mujhe|mujhko|"
    r"please|plz|yaar|bhai|the|a|an|my|from|to|via|tak|se|say|sy|par|pe|ko|ke|ki|ka|mein|main|"
    r"kya|kahan|kidhar|kaunsa|options?|directions?|way|go|get|travel|ride|take|reach|best|how|do|i|"
    r"can|want|need|tell|me|show|for|is|there|any)\b",
    re.IGNORECASE,
)

# Ambiguous umbrella area names — NEVER silently auto-resolve these to one unrelated sub-area!
EXPLICIT_AMBIGUOUS_TERMS: Dict[str, str] = {
    "gulshan": "Multiple distinct places contain 'Gulshan' (e.g., Gulshan-e-Iqbal, Gulshan Chowrangi, Gulshan-e-Hadeed, Gulshan-e-Bihar).",
    "jauhar": "Multiple distinct stops are in Gulistan-e-Jauhar (e.g., Jauhar Chowrangi, Jauhar Mor, Jauhar Square).",
    "johar": "Multiple distinct stops are in Gulistan-e-Jauhar (e.g., Jauhar Chowrangi, Jauhar Mor, Jauhar Square).",
    "malir": "Multiple distinct stops contain 'Malir' (e.g., Malir Halt, Malir 15, Malir City, CMH Malir Cantt).",
    "safoora": "Multiple distinct stops contain 'Safoora' (e.g., Safoora Chowrangi, Safoora Goth, Safoora).",
    "nazimabad": "Multiple distinct stops contain 'Nazimabad' (e.g., Nazimabad Chowrangi, North Nazimabad, Nazimabad No 7).",
    "korangi": "Multiple distinct stops contain 'Korangi' (e.g., Korangi Crossing, Korangi No 5, Korangi No 6).",
    "dha": "Multiple distinct DHA phases exist (e.g., DHA Phase 2, DHA Phase 6, DHA Phase 7).",
}

# Distinct localities sharing a word — used to guarantee we NEVER cross-match them via fuzzy matching
DISTINCT_LOCALITY_QUALIFIERS = {
    "iqbal", "hadeed", "bihar", "ghazi", "maymar", "bahar", "roofi", "farooq", "umar", "zohra", "jauhar", "kaneez",
}


def replace_urdu_phrases(text: str) -> str:
    """Convert known Urdu script stop names and separators into comparison text."""
    out = text
    # Sort longest Urdu phrase first so Gulshan-e-Iqbal matches before Gulshan
    for ur, en in sorted(URDU_PHRASE_MAP.items(), key=lambda kv: len(kv[0]), reverse=True):
        out = out.replace(ur, f" {en} ")
    out = out.replace("سے", " se ").replace("تک", " tak ").replace("جانا ہے", " jana hai ")
    out = out.replace("کیسے جاؤں", " kaise jaun ")
    return out


def normalize_text(text: str, apply_equivalents: bool = True) -> str:
    """Normalize stop names for robust matching without losing distinguishing qualifiers."""
    if not text:
        return ""
    s = replace_urdu_phrases(str(text))
    s = s.lower().strip()
    # Replace underscores, slashes, hyphens, hashes, dots, and commas with spaces
    s = re.sub(r"[_\-/,.;:()]+", " ", s)
    s = s.replace("#", " no ")
    s = re.sub(r"\s+", " ", s).strip()
    if not apply_equivalents:
        return s

    tokens = []
    for tok in s.split():
        # Convert standalone "e" in "gulshan e iqbal" cleanly
        if tok == "e":
            tokens.append("e")
            continue
        tokens.append(_TOKEN_EQUIVALENTS.get(tok, tok))
    return " ".join(tokens)


def canonical_stop_key(name: str) -> str:
    """Build a deterministic database stop_key from a stop name."""
    base = normalize_text(name, apply_equivalents=False)
    slug = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    return slug or "unnamed_stop"


def format_display_stop_name(raw_name: str) -> str:
    """Convert Zenodo underscore_names cleanly to human-readable Karachi names."""
    s = str(raw_name).strip().replace("_", " ")
    # Preserve known acronyms and proper capitalization
    special = {
        "nipa": "NIPA",
        "ftc": "FTC",
        "cod": "COD",
        "dha": "DHA",
        "kda": "KDA",
        "kpt": "KPT",
        "paf": "PAF",
        "pso": "PSO",
        "pib": "PIB",
        "cmh": "CMH",
        "cbm": "CBM",
        "iba": "IBA",
        "ned": "NED",
        "ku": "KU",
        "ici": "ICI",
        "i.i.chundrigar": "I.I. Chundrigar",
        "i.i": "I.I.",
        "m.a": "M.A.",
        "f.b": "F.B.",
        "site": "SITE",
        "nadra": "NADRA",
        "nha": "NHA",
        "parco": "PARCO",
        "kia": "KIA",
        "pia": "PIA",
        "e": "e",
        "no": "No",
        "no.": "No.",
        "to": "to",
        "of": "of",
        "and": "and",
    }
    words = []
    for i, w in enumerate(s.split()):
        wl = w.lower()
        if wl in special:
            words.append(special[wl] if not (i == 0 and wl == "e") else "E")
        elif wl.startswith("i.i."):
            words.append("I.I. " + w[4:].title())
        elif wl.startswith("m.a"):
            words.append("M.A. " + w[3:].lstrip(".").title())
        elif re.match(r"^[0-9]+[a-z]?$", wl):
            words.append(w.upper())
        else:
            # Handle hyphenated tokens like "Gulshan-e-Iqbal"
            parts = []
            for p in w.split("-"):
                pl = p.lower()
                if pl == "e":
                    parts.append("e")
                elif pl in special:
                    parts.append(special[pl])
                else:
                    parts.append(p.capitalize())
            words.append("-".join(parts))
    return re.sub(r"\s+", " ", " ".join(words)).strip()


def _locality_conflict(q_norm: str, c_norm: str) -> bool:
    """Return True if query and candidate explicitly name DIFFERENT locality qualifiers.

    Prevents e.g. 'Gulshan-e-Iqbal' from ever matching 'Gulshan-e-Hadeed' or 'Gulshan-e-Bihar'.
    """
    q_tokens = set(q_norm.split())
    c_tokens = set(c_norm.split())
    q_quals = q_tokens.intersection(DISTINCT_LOCALITY_QUALIFIERS)
    c_quals = c_tokens.intersection(DISTINCT_LOCALITY_QUALIFIERS)
    if q_quals and c_quals and not q_quals.intersection(c_quals):
        return True
    if q_quals and not c_quals:
        return True
    return False


def build_default_aliases_for_stop(canonical_name: str) -> List[Tuple[str, str, int]]:
    """Generate safe (alias_text, language, is_ambiguous) entries for a canonical stop."""
    aliases: List[Tuple[str, str, int]] = []
    lower = canonical_name.lower()

    # Exact clean normalized variant without hyphens/punctuation
    no_punct = re.sub(r"[-_/]+", " ", canonical_name).strip()
    if no_punct.lower() != lower:
        aliases.append((no_punct, "en", 0))

    # Specific well-known Karachi short spellings (non-ambiguous only!)
    known_specific = {
        "nipa chowrangi": [("NIPA", "abbr", 0), ("Nipa Chowrangi", "en", 0), ("نیپا", "ur", 0)],
        "gulshan-e-iqbal": [("Gulshan Iqbal", "en", 0), ("Gulshan Iqbal Block 13", "en", 0), ("Gulshan e Iqbal", "roman_ur", 0), ("گلشن اقبال", "ur", 0)],
        "gulshan-e-hadeed": [("Gulshan Hadeed", "en", 0), ("Gulshan-e-Hadeed", "en", 0), ("Gulshan e Hadeed", "roman_ur", 0), ("گلشن حدید", "ur", 0)],
        "gulshan-e-bihar": [("Gulshan Bihar", "en", 0), ("Gulshan-e-Bihar", "en", 0), ("Gulshan e Bihar", "roman_ur", 0), ("گلشن بہار", "ur", 0)],
        "gulshan-e-bihar orangi town": [("Gulshan-e-Bihar", "en", 0), ("Gulshan Bihar", "en", 0)],
        "merewether tower": [("Merewether", "en", 0), ("میری ویدر ٹاور", "ur", 0)],
        "tower": [("ٹاور", "ur", 0)],
        "saddar": [("Sadar", "roman_ur", 0), ("صدر", "ur", 0)],
        "numaish": [("Numaish Chowrangi", "en", 0), ("نمائش", "ur", 0)],
        "numaish chowrangi": [("Numaish", "en", 0), ("نمائش", "ur", 0)],
        "sohrab goth": [("Sorab Goth", "roman_ur", 0), ("سہراب گوٹھ", "ur", 0)],
        "malir halt": [("ملیر ہالٹ", "ur", 0)],
        "tariq road": [("طارق روڈ", "ur", 0)],
        "clifton": [("کلفٹن", "ur", 0)],
        "quaidabad": [("Qaidabad", "roman_ur", 0), ("قائدآباد", "ur", 0)],
        "safoora chowrangi": [("صفورہ چورنگی", "ur", 0)],
        "hassan square": [("Hassan Sq", "abbr", 0), ("حسن اسکوائر", "ur", 0)],
        "bahadurabad": [("بہادرآباد", "ur", 0)],
        "karsaz": [("کارساز", "ur", 0)],
        "drigh road": [("ڈریگ روڈ", "ur", 0)],
        "pehlwan goth": [("Pehalwan Goth", "roman_ur", 0), ("پہلوان گوٹھ", "ur", 0)],
        "jauhar chowrangi": [("Johar Chowrangi", "roman_ur", 0), ("Johar Mor", "roman_ur", 0), ("جوہر چورنگی", "ur", 0)],
        "jauhar mor": [("Johar Mor", "roman_ur", 0), ("Johar Chowrangi", "roman_ur", 0), ("جوہر موڑ", "ur", 0)],
        "north nazimabad": [("North Nazimabad Chowrangi", "en", 0), ("نورث ناظم آباد", "ur", 0)],
    }
    if lower in known_specific:
        aliases.extend(known_specific[lower])

    # Common word swap "Chowrangi" <-> "Chorangi"
    if "chowrangi" in lower:
        aliases.append((canonical_name.replace("Chowrangi", "Chorangi").replace("chowrangi", "chorangi"), "roman_ur", 0))
    if "3 talwar" in lower:
        aliases.extend([("Teen Talwar", "roman_ur", 0), ("تین تلوار", "ur", 0)])
    if "2 talwar" in lower:
        aliases.extend([("Do Talwar", "roman_ur", 0), ("دو تلوار", "ur", 0)])
    if "teen talwar" in lower:
        aliases.extend([("3 Talwar", "en", 0), ("تین تلوار", "ur", 0)])
    if "do talwar" in lower:
        aliases.extend([("2 Talwar", "en", 0), ("دو تلوار", "ur", 0)])

    return aliases


def resolve_stop_query(
    raw_query: str,
    stops_catalog: Sequence[Dict[str, object]],
    aliases_map: Optional[Dict[str, List[int]]] = None,
    max_suggestions: int = 6,
) -> StopResolution:
    """Resolve a user stop phrase conservatively against the real stops catalog.

    Rules:
    - Never merges distinct areas like Gulshan-e-Iqbal, Gulshan-e-Hadeed, Gulshan-e-Bihar.
    - Returns status='ambiguous' when a broad term matches multiple distinct stops.
    - Returns status='not_found' when no confident match exists (fuzzy suggestions only,
      never auto-selecting an unrelated destination like 'Sarghambat').
    """
    query = (raw_query or "").strip()
    if not query:
        return StopResolution(query=query, status="not_found", message="No stop name provided.")

    q_norm = normalize_text(query)
    if not q_norm:
        return StopResolution(query=query, status="not_found", message=f"Could not read '{query}'.")

    by_id: Dict[int, Dict[str, object]] = {}
    exact_name_hits: List[StopCandidate] = []
    for row in stops_catalog:
        sid = int(row["id"]) if row.get("id") is not None else -1
        by_id[sid] = row
        cname = str(row["canonical_name"])
        area = str(row.get("area_name") or "")
        c_norm = normalize_text(cname)
        if c_norm == q_norm:
            exact_name_hits.append(StopCandidate(sid, cname, area, 1.0, "exact"))

    # Umbrella/locality terms are ambiguous even if a dataset happens to contain
    # one exact canonical stop with that short name.
    if q_norm in EXPLICIT_AMBIGUOUS_TERMS:
        umbrella_hits: List[StopCandidate] = []
        pattern = re.compile(r"\b" + re.escape(q_norm) + r"\b")
        for row in stops_catalog:
            cname = str(row["canonical_name"])
            c_norm = normalize_text(cname)
            if pattern.search(c_norm):
                sid = int(row["id"]) if row.get("id") is not None else -1
                umbrella_hits.append(StopCandidate(sid, cname, str(row.get("area_name") or ""), 0.9, "partial"))
        umbrella_hits.sort(
            key=lambda c: (
                0 if any(k in c.stop_name.lower() for k in ("iqbal", "chowrangi", "hadeed", "bihar", "halt", "crossing", "mor")) else 1,
                len(c.stop_name),
                c.stop_name,
            )
        )
        return StopResolution(
            query=query,
            status="ambiguous",
            candidates=umbrella_hits[:max_suggestions],
            message=EXPLICIT_AMBIGUOUS_TERMS[q_norm] + " Please clarify which stop you mean.",
        )

    # 1. Exact canonical match (always wins if unique)
    if len(exact_name_hits) == 1:
        return StopResolution(
            query=query,
            status="resolved",
            matched_stop=exact_name_hits[0],
            candidates=exact_name_hits,
        )
    if len(exact_name_hits) > 1:
        return StopResolution(
            query=query,
            status="ambiguous",
            candidates=exact_name_hits[:max_suggestions],
            message=f"Multiple stops match '{query}'. Please pick the exact one.",
        )

    # 2. Explicit umbrella/ambiguous locality check (e.g., "Gulshan", "Jauhar", "Malir")
    if q_norm in EXPLICIT_AMBIGUOUS_TERMS:
        umbrella_hits: List[StopCandidate] = []
        pattern = re.compile(r"\b" + re.escape(q_norm) + r"\b")
        for row in stops_catalog:
            cname = str(row["canonical_name"])
            c_norm = normalize_text(cname)
            if pattern.search(c_norm):
                sid = int(row["id"]) if row.get("id") is not None else -1
                umbrella_hits.append(StopCandidate(sid, cname, str(row.get("area_name") or ""), 0.9, "partial"))
        if umbrella_hits:
            # Prefer well-known main hubs first while keeping distinct sub-areas visible
            umbrella_hits.sort(
                key=lambda c: (
                    0 if any(k in c.stop_name.lower() for k in ("iqbal", "chowrangi", "hadeed", "bihar", "halt", "crossing", "mor")) else 1,
                    len(c.stop_name),
                    c.stop_name,
                )
            )
            return StopResolution(
                query=query,
                status="ambiguous",
                candidates=umbrella_hits[:max_suggestions],
                message=EXPLICIT_AMBIGUOUS_TERMS[q_norm] + " Please clarify which stop you mean.",
            )
        return StopResolution(
            query=query,
            status="ambiguous",
            candidates=[],
            message=EXPLICIT_AMBIGUOUS_TERMS[q_norm] + " Please clarify which stop you mean.",
        )

    # 3. Exact alias lookup from SQLite stop_aliases table
    if aliases_map and q_norm in aliases_map:
        matched_ids = list(dict.fromkeys(aliases_map[q_norm]))
        alias_cands = [
            StopCandidate(
                sid,
                str(by_id[sid]["canonical_name"]),
                str(by_id[sid].get("area_name") or ""),
                0.98,
                "alias",
            )
            for sid in matched_ids
            if sid in by_id
        ]
        if len(alias_cands) == 1:
            return StopResolution(query=query, status="resolved", matched_stop=alias_cands[0], candidates=alias_cands)
        if len(alias_cands) > 1:
            return StopResolution(
                query=query,
                status="ambiguous",
                candidates=alias_cands[:max_suggestions],
                message=f"'{query}' matches multiple distinct stops. Please clarify which one you need.",
            )

    # 4. Whole-phrase containment (strictly respecting distinct locality qualifiers)
    phrase_pattern = re.compile(r"\b" + re.escape(q_norm) + r"\b")
    contained: List[StopCandidate] = []
    for row in stops_catalog:
        cname = str(row["canonical_name"])
        c_norm = normalize_text(cname)
        if _locality_conflict(q_norm, c_norm):
            continue
        if phrase_pattern.search(c_norm):
            sid = int(row["id"]) if row.get("id") is not None else -1
            contained.append(StopCandidate(sid, cname, str(row.get("area_name") or ""), 0.85, "contains"))

    if len(contained) == 1 and len(q_norm.split()) >= 2:
        # Safe only for multi-word unambiguous queries like "gulshan iqbal block" -> check overlap
        return StopResolution(query=query, status="resolved", matched_stop=contained[0], candidates=contained)
    if len(contained) == 1 and len(q_norm) >= 4:
        return StopResolution(
            query=query,
            status="resolved",
            matched_stop=contained[0],
            candidates=contained,
        )
    if len(contained) > 1:
        contained.sort(key=lambda c: (len(c.stop_name), c.stop_name))
        return StopResolution(
            query=query,
            status="ambiguous",
            candidates=contained[:max_suggestions],
            message=f"'{query}' matches {len(contained)} stops in our database. Please choose the exact stop.",
        )

    # 5. Conservative fuzzy suggestions ONLY (never auto-selects unrelated destinations!)
    fuzzy_suggestions: List[StopCandidate] = []
    for row in stops_catalog:
        cname = str(row["canonical_name"])
        c_norm = normalize_text(cname)
        if _locality_conflict(q_norm, c_norm):
            continue
        ratio = difflib.SequenceMatcher(None, q_norm, c_norm).ratio()
        if ratio >= 0.72:
            sid = int(row["id"]) if row.get("id") is not None else -1
            fuzzy_suggestions.append(StopCandidate(sid, cname, str(row.get("area_name") or ""), round(ratio, 3), "fuzzy"))

    fuzzy_suggestions.sort(key=lambda c: (-c.score, c.stop_name))
    top_suggestions = fuzzy_suggestions[:4]
    if top_suggestions:
        names = ", ".join(c.stop_name for c in top_suggestions)
        msg = (
            f"'{query}' was not found as an exact stop in the database. "
            f"Did you mean: {names}? Please clarify your exact landmark."
        )
    else:
        msg = (
            f"'{query}' is not currently in our verified transport database. "
            "Please check the spelling or specify a nearby major chowrangi/landmark."
        )
    return StopResolution(query=query, status="not_found", candidates=top_suggestions, message=msg)


def _clean_extracted_phrase(fragment: str) -> str:
    """Trim Roman Urdu/English conversational filler from an extracted origin/dest clause."""
    cleaned = re.sub(r"[?.!,;:\"']+", " ", fragment)
    cleaned = _ROMAN_URDU_TRAILING_NOISE.sub(" ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def extract_query_clauses(text: str) -> Tuple[Optional[str], Optional[str]]:
    """Extract raw (origin_phrase, dest_phrase) from English, Roman Urdu, or Urdu queries.

    Works even when one or both locations are NOT in the database, e.g.:
    - "Gulshan se Sarghambat jana hai" -> ("Gulshan", "Sarghambat")
    - "How do I go from Saddar to NIPA?" -> ("Saddar", "NIPA")
    - "Clifton se NIPA Chowrangi kaise jaun?" -> ("Clifton", "NIPA Chowrangi")
    """
    if not text or not text.strip():
        return None, None

    normalized_input = replace_urdu_phrases(text.strip())
    normalized_input = re.sub(r"\s+", " ", normalized_input).strip()

    # Pattern 1: "<origin> se|say|sy <dest>" (Roman Urdu)
    m_ur = re.search(
        r"(?:mujhe\s+|main\s+)?(.+?)\s+(?:se|say|sy)\s+(.+?)(?:\s+(?:tak|jana|jaana|jaun|jaon|kaise|kesay|kese|ki|ke|ka|bus|route|routes|hai|hain|batao|bataen|bataiye|jaunga|jaungi|jaen|jaye|par|ko)\b|[?.!]|$)",
        normalized_input,
        re.IGNORECASE,
    )
    if m_ur:
        o = _clean_extracted_phrase(m_ur.group(1))
        d = _clean_extracted_phrase(m_ur.group(2))
        if o and d:
            return o, d

    # Pattern 2: "from <origin> to <dest>" (English)
    m_en = re.search(
        r"\bfrom\s+(.+?)\s+to\s+(.+?)(?:\s+(?:by|via|using|on|bus|route|routes|please|how|can|in|today)\b|[?.!]|$)",
        normalized_input,
        re.IGNORECASE,
    )
    if m_en:
        o = _clean_extracted_phrase(m_en.group(1))
        d = _clean_extracted_phrase(m_en.group(2))
        if o and d:
            return o, d

    # Pattern 3: "<origin> to|tak <dest>" (short queries like "Saddar to NIPA")
    m_short = re.search(
        r"^(.+?)\s+(?:to|tak)\s+(.+?)(?:\s+(?:bus|route|routes|kaise|please|fare|kiraya)\b|[?.!]|$)",
        normalized_input,
        re.IGNORECASE,
    )
    if m_short:
        o = _clean_extracted_phrase(m_short.group(1))
        d = _clean_extracted_phrase(m_short.group(2))
        if o and d:
            return o, d

    return None, None


def extract_and_resolve_trip(
    text: str,
    stops_catalog: Sequence[Dict[str, object]],
    aliases_map: Optional[Dict[str, List[int]]] = None,
) -> Tuple[Optional[StopResolution], Optional[StopResolution]]:
    """Extract origin and destination from natural text and resolve both safely.

    Never manufactures a missing destination!
    """
    raw_o, raw_d = extract_query_clauses(text)
    if raw_o and raw_d:
        res_o = resolve_stop_query(raw_o, stops_catalog, aliases_map=aliases_map)
        res_d = resolve_stop_query(raw_d, stops_catalog, aliases_map=aliases_map)
        return res_o, res_d

    # Fallback: scan text for exact known canonical names/aliases when no preposition pattern matched
    norm_text = f" {normalize_text(text)} "
    candidates: List[Tuple[str, int, str]] = []
    for row in stops_catalog:
        sid = int(row["id"]) if row.get("id") is not None else -1
        cname = str(row["canonical_name"])
        c_norm = normalize_text(cname)
        if len(c_norm) >= 3:
            candidates.append((c_norm, sid, cname))
    candidates.sort(key=lambda x: len(x[0]), reverse=True)

    hits: List[Tuple[int, int, StopCandidate]] = []
    for phrase, sid, cname in candidates:
        for m in re.finditer(r"\b" + re.escape(phrase) + r"\b", norm_text):
            s, e = m.span()
            if any(not (e <= hs or s >= he) for hs, he, _ in hits):
                continue
            hits.append((s, e, StopCandidate(sid, cname, "", 1.0, "exact")))

    hits.sort(key=lambda x: x[0])
    unique: List[StopCandidate] = []
    for _, _, cand in hits:
        if all(u.stop_id != cand.stop_id for u in unique):
            unique.append(cand)

    if len(unique) >= 2:
        return (
            StopResolution(unique[0].stop_name, "resolved", unique[0], [unique[0]]),
            StopResolution(unique[1].stop_name, "resolved", unique[1], [unique[1]]),
        )
    if len(unique) == 1:
        return StopResolution(unique[0].stop_name, "resolved", unique[0], [unique[0]]), None
    return None, None
