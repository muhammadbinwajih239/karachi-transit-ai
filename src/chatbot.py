"""Google Gemini AI travel assistant using the official google-genai SDK with strict database grounding."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

from src.config import get_gemini_api_key, get_gemini_model
from src.route_finder import JourneyOption
from src.stop_matcher import StopResolution

try:
    from google import genai
    from google.genai import types

    GENAI_SDK_AVAILABLE = True
except ImportError:  # pragma: no cover
    genai = None  # type: ignore[assignment]
    types = None  # type: ignore[assignment]
    GENAI_SDK_AVAILABLE = False

_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z\-_]{10,}")


def sanitize_gemini_error(exc: Exception, api_key: str, model_name: str) -> Tuple[str, str]:
    err_msg = str(exc)
    if api_key:
        err_msg = err_msg.replace(api_key, "[REDACTED]")
    err_msg = _KEY_PATTERN.sub("[REDACTED]", err_msg)
    err_lower = err_msg.lower()

    if any(tok in err_lower for tok in ("api_key_invalid", "api key not valid", "invalid api key", "unauthorized", "401", "403", "permission_denied")):
        return (
            "invalid_key",
            "API key was rejected by Google Gemini. Verify `GEMINI_API_KEY` in your `.env` file and confirm the key is active in Google AI Studio.",
        )
    if any(tok in err_lower for tok in ("quota", "resource_exhausted", "429", "rate limit", "rate_limit")):
        return (
            "quota",
            "Gemini API quota or rate limit was reached. Wait a moment or check your Google AI Studio usage limits.",
        )
    if any(tok in err_lower for tok in ("not_found", "not found", "404", "does not exist")):
        return (
            "model_not_found",
            f"Configured model `{model_name}` was not found or is unavailable. Update `GEMINI_MODEL` in `.env` to a supported model (e.g., `gemini-3.5-flash-lite`).",
        )
    if any(tok in err_lower for tok in ("getaddrinfo", "connecterror", "timeout", "timed out", "network", "unreachable", "ssl")):
        return (
            "network",
            "Could not reach the Google Gemini API over the network. Check your internet connection or firewall/proxy settings.",
        )
    return (
        "error",
        f"Gemini API request failed ({type(exc).__name__}). Verify your `.env` key, model (`{model_name}`), and internet connection.",
    )


def _check_local_config() -> Tuple[bool, str, str, str]:
    model_name = get_gemini_model()
    if not GENAI_SDK_AVAILABLE:
        return (
            False,
            "missing_sdk",
            "The `google-genai` package is not installed. Run `pip install -r requirements.txt`.",
            model_name,
        )
    api_key = get_gemini_api_key()
    if not api_key:
        return (
            False,
            "missing_key",
            "`GEMINI_API_KEY` is missing or empty in `.env`. Copy `.env.example` to `.env`, add your key, and restart the app.",
            model_name,
        )
    return (
        True,
        "configured",
        f"Gemini API key detected for model `{model_name}` (not yet live-verified).",
        model_name,
    )


def get_gemini_status(verify_live: bool = False) -> Tuple[bool, str, str]:
    is_online, _, msg, model_name = verify_gemini_connection() if verify_live else _check_local_config()
    return is_online, msg, model_name


def verify_gemini_connection() -> Tuple[bool, str, str, str]:
    ok, code, msg, model_name = _check_local_config()
    if not ok:
        return False, code, msg, model_name

    api_key = get_gemini_api_key()
    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents="Reply with exactly: OK",
            config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=16),
        )
        text = (response.text or "").strip()
        if not text:
            return (
                False,
                "empty_response",
                f"Gemini model `{model_name}` responded with empty output. Retry or verify model compatibility.",
                model_name,
            )
        return True, "online", f"Gemini AI verified online (model: `{model_name}`).", model_name
    except Exception as exc:
        err_code, friendly = sanitize_gemini_error(exc, api_key=api_key, model_name=model_name)
        return False, err_code, friendly, model_name


def build_grounding_context(
    known_stops: Sequence[str],
    matched_origin: Optional[str],
    matched_dest: Optional[str],
    journeys: Sequence[JourneyOption],
    active_alerts: Sequence[Dict[str, object]],
    vehicle_counts: Dict[str, int],
    origin_resolution: Optional[StopResolution] = None,
    dest_resolution: Optional[StopResolution] = None,
) -> str:
    """Serialize real route finder results, ambiguity/missing-stop signals, and provenance."""
    lines: List[str] = [
        "=== CURRENT DATABASE SUMMARY ===",
        "Route counts by vehicle type: " + ", ".join(f"{k}: {v}" for k, v in vehicle_counts.items() if v > 0),
        f"Total stops indexed in database: {len(known_stops)}",
        "Sample major stops (NOT exhaustive): " + (", ".join(list(known_stops)[:25]) if known_stops else "None"),
        "",
        "=== STOP RESOLUTION & ROUTE FINDER RESULT ===",
    ]

    def _describe_res(label: str, res: Optional[StopResolution]) -> None:
        if res is None:
            return
        if res.status == "resolved" and res.matched_stop:
            lines.append(f"{label} resolved: {res.matched_stop.stop_name} (exact/alias match)")
        elif res.status == "ambiguous":
            cands = ", ".join(c.stop_name for c in res.candidates)
            lines.append(
                f"{label} AMBIGUOUS ('{res.query}'): {res.message} Candidates in DB: {cands}. "
                "INSTRUCTION: DO NOT pick one silently — ask the user to clarify which exact stop!"
            )
        else:
            cands = ", ".join(c.stop_name for c in res.candidates)
            lines.append(
                f"{label} NOT FOUND ('{res.query}'): {res.message}"
                + (f" Possible similar names: {cands}." if cands else "")
                + " INSTRUCTION: NEVER invent or substitute a fictional destination!"
            )

    if origin_resolution or dest_resolution:
        _describe_res("Origin", origin_resolution)
        _describe_res("Destination", dest_resolution)

    if matched_origin and matched_dest:
        lines.append(f"Route search executed: {matched_origin} -> {matched_dest}")
        if journeys:
            for i, j in enumerate(journeys, start=1):
                lines.append(
                    f"Option {i}: {j.transfer_count} transfer(s) | {j.total_hops} stop hops | "
                    f"Status: {j.verification_label} | Fare: {j.fare_display} | Travel time: Not available"
                )
                for idx, leg in enumerate(j.legs, start=1):
                    stop_names = " -> ".join(s.stop_name for s in leg.stops)
                    lines.append(
                        f"  Leg {idx}: {leg.vehicle_type} {leg.route_code} ({leg.route_name}) "
                        f"[{leg.data_category} | OpStatus: {leg.operating_status} | Source: {leg.source_name}] "
                        f"| Stops: {stop_names}"
                    )
                    if idx - 1 < len(j.walking_transfers) and j.walking_transfers[idx - 1] is not None:
                        wt = j.walking_transfers[idx - 1]
                        lines.append(f"  Walking transfer: {wt.note}")
                if j.transfer_stops:
                    lines.append(f"  Transfer stop(s): {', '.join(j.transfer_stops)}")
        else:
            lines.append("Result: No direct, 1-transfer, or 2-transfer route found in the current database.")

    lines.append("")
    lines.append("=== ACTIVE ROAD & TRAFFIC ALERTS (NOT A LIVE FEED) ===")
    if active_alerts:
        for alert in active_alerts:
            lines.append(
                f"- [{alert.get('verification_label', 'DEMO ALERT, NOT VERIFIED')}] "
                f"{alert.get('title')} at {alert.get('location')} "
                f"(Severity: {alert.get('severity')}, Source: {alert.get('source')}, "
                f"Expires: {alert.get('expires_at')}): {alert.get('description')}"
            )
    else:
        lines.append("No active alerts recorded in the database.")

    return "\n".join(lines)


def build_system_instruction(language_pref: str = "Auto") -> str:
    if language_pref == "Roman Urdu":
        lang_rule = "Always respond in simple, friendly Roman Urdu (Urdu written in English letters)."
    elif language_pref == "English":
        lang_rule = "Always respond in clear, simple English."
    else:
        lang_rule = (
            "Match the user's language: reply in Roman Urdu if they write Roman Urdu "
            "(e.g., 'kaise', 'se', 'jaun', 'jana hai', 'bus', 'kahan', 'kitna'), otherwise reply in simple English."
        )

    return (
        "You are Karachi Transit AI, a helpful and strictly honest public transport navigation assistant for Karachi.\n"
        f"{lang_rule}\n\n"
        "STRICT TRUTH & SAFETY RULES:\n"
        "1. ONLY use routes, stop names, transfer hubs, walking transfers, fares, and alerts listed in DATABASE CONTEXT.\n"
        "2. NEVER invent bus numbers, stops, landmarks, fares, travel times, road closures, or live arrivals.\n"
        "3. If Origin or Destination is marked AMBIGUOUS, list the exact candidate stops from the context and ask the user which one they meant. Do NOT guess between distinct areas (e.g., Gulshan-e-Iqbal vs Gulshan-e-Hadeed vs Gulshan-e-Bihar).\n"
        "4. If Origin or Destination is marked NOT FOUND, clearly state that it is not currently in the database and ask the user to clarify the landmark or nearest major chowrangi.\n"
        "5. Clearly distinguish data status: 'Source-published' (official SMTA directory), 'Unverified' (2024 Habib University Zenodo dataset — not guaranteed active today), 'Independently verified', or 'DEMO DATA, NOT VERIFIED'.\n"
        "6. If a route is listed as Inactive by SMTA, explicitly warn the user.\n"
        "7. If fare or travel time is 'Not available', say it is unavailable — never guess.\n"
        "8. If no route exists, say so honestly and suggest Transport Information → Admin Tools to add verified data.\n"
        "9. Keep replies concise, clear, and formatted as easy steps."
    )


def _needs_clarification(
    origin_res: Optional[StopResolution],
    dest_res: Optional[StopResolution],
) -> bool:
    for r in (origin_res, dest_res):
        if r is not None and r.status in ("ambiguous", "not_found"):
            return True
    return False


def build_fallback_reply(
    matched_origin: Optional[str],
    matched_dest: Optional[str],
    journeys: Sequence[JourneyOption],
    active_alerts: Sequence[Dict[str, object]],
    language_pref: str = "Auto",
    offline_reason: str = "",
    origin_resolution: Optional[StopResolution] = None,
    dest_resolution: Optional[StopResolution] = None,
) -> str:
    """Generate a factual offline summary including ambiguity and missing-destination clarification."""
    use_roman_urdu = language_pref == "Roman Urdu"

    if _needs_clarification(origin_resolution, dest_resolution):
        parts: List[str] = []
        if use_roman_urdu:
            parts.append("Baraye meharbani exact stop ki wazahat kar dein:")
        else:
            parts.append("Please clarify your exact stop(s) before I search routes:")
        for label, res in [("Origin", origin_resolution), ("Destination", dest_resolution)]:
            if res is None:
                continue
            if res.status == "resolved" and res.matched_stop:
                parts.append(f"- **{label}:** {res.matched_stop.stop_name} (matched)")
            elif res.status == "ambiguous":
                opts = ", ".join(f"**{c.stop_name}**" for c in res.candidates)
                parts.append(f"- **{label} ('{res.query}'):** {res.message} Options: {opts}")
            else:
                parts.append(f"- **{label} ('{res.query}'):** {res.message}")
        return "\n".join(parts)

    if matched_origin and matched_dest:
        if journeys:
            top = journeys[0]
            if use_roman_urdu:
                lines = [
                    f"**Offline Route Summary ({matched_origin} se {matched_dest}):**",
                    f"Status: `{top.verification_label}` ({top.transfer_count} transfer).",
                ]
                for idx, leg in enumerate(top.legs, start=1):
                    lines.append(
                        f"- Leg {idx}: **{leg.vehicle_type} {leg.route_code}** ({leg.route_name}) — "
                        f"{leg.boarding_stop} se {leg.dropoff_stop} tak ({leg.stops_traveled} stops, {leg.operating_status})."
                    )
                if top.transfer_stops:
                    lines.append(f"- Transfer: **{', '.join(top.transfer_stops)}** par badlein.")
                lines.append(f"- Kiraya (Fare): {top.fare_display}")
            else:
                lines = [
                    f"**Offline Route Summary ({matched_origin} to {matched_dest}):**",
                    f"Data status: `{top.verification_label}` ({top.transfer_count} transfer(s)).",
                ]
                lines.extend(f"- {step}" for step in top.plain_steps)
                lines.append(f"- Estimated fare: {top.fare_display}")
            return "\n".join(lines)

        if use_roman_urdu:
            return (
                f"**{matched_origin} se {matched_dest}** ke liye maujooda database mein "
                "koi direct, 1-transfer, ya 2-transfer route nahi mila. Verify shuda CSV routes Transport Information → Admin Tools mein import karein."
            )
        return (
            f"No direct, 1-transfer, or 2-transfer route was found between **{matched_origin}** and **{matched_dest}** "
            "in the current database. You can add or import verified CSV routes in Transport Information → Admin Tools."
        )

    alert_note = (
        f"There are currently {len(active_alerts)} active alert(s) in Traffic Alerts (check Demo vs Verified labels)."
        if active_alerts
        else "There are no active alerts recorded right now."
    )
    reason_prefix = offline_reason.strip() if offline_reason.strip() else "Gemini AI is currently offline."
    if use_roman_urdu:
        return (
            f"Abhi Gemini AI offline hai ({reason_prefix}). "
            "Aap do stops ka naam likh kar offline search kar sakte hain, maslan: *'Saddar se NIPA kaise jaun?'* "
            f"{alert_note}"
        )
    return (
        f"{reason_prefix} "
        "You can still ask using two stop names from the database, for example: *'How do I go from Saddar to NIPA?'* "
        f"{alert_note}"
    )


def generate_chat_reply(
    user_message: str,
    chat_history: Sequence[Dict[str, str]],
    language_pref: str,
    grounding_context: str,
    matched_origin: Optional[str],
    matched_dest: Optional[str],
    journeys: Sequence[JourneyOption],
    active_alerts: Sequence[Dict[str, object]],
    origin_resolution: Optional[StopResolution] = None,
    dest_resolution: Optional[StopResolution] = None,
) -> Tuple[str, bool]:
    ok, _, status_msg, model_name = _check_local_config()
    if not ok:
        fallback = build_fallback_reply(
            matched_origin=matched_origin,
            matched_dest=matched_dest,
            journeys=journeys,
            active_alerts=active_alerts,
            language_pref=language_pref,
            offline_reason=status_msg,
            origin_resolution=origin_resolution,
            dest_resolution=dest_resolution,
        )
        return f"*{status_msg}*\n\n{fallback}", False

    api_key = get_gemini_api_key()
    try:
        client = genai.Client(api_key=api_key)
        recent_turns = []
        for msg in chat_history[-6:]:
            role_label = "User" if msg.get("role") == "user" else "Assistant"
            recent_turns.append(f"{role_label}: {msg.get('content', '')}")
        history_text = "\n".join(recent_turns)

        prompt = (
            f"DATABASE CONTEXT:\n{grounding_context}\n\n"
            + (f"RECENT CONVERSATION:\n{history_text}\n\n" if history_text else "")
            + f"USER QUESTION:\n{user_message}"
        )

        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=build_system_instruction(language_pref),
                temperature=0.2,
            ),
        )
        text = (response.text or "").strip()
        if not text:
            return "Gemini returned an empty response. Please try rephrasing your travel question.", False
        return text, True
    except Exception as exc:
        _, friendly = sanitize_gemini_error(exc, api_key=api_key, model_name=model_name)
        fallback = build_fallback_reply(
            matched_origin=matched_origin,
            matched_dest=matched_dest,
            journeys=journeys,
            active_alerts=active_alerts,
            language_pref=language_pref,
            offline_reason=friendly,
            origin_resolution=origin_resolution,
            dest_resolution=dest_resolution,
        )
        return f"**Gemini Connection Notice:** {friendly}\n\n{fallback}", False
