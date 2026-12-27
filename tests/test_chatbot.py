"""Tests for Gemini AI chatbot grounding, missing-key fallback, and SDK call shape."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from src import chatbot
from src import config
from src.database import get_alerts, get_database_stats, init_db, load_routes_flat_df
from src.route_finder import find_routes


def _sample_data(tmp_path: Path):
    db_file = tmp_path / "chat.db"
    init_db(db_path=db_file, seed_demo=True)
    df = load_routes_flat_df(db_path=db_file)
    stops = sorted(df["stop_name"].dropna().unique().tolist())
    stats = get_database_stats(db_path=db_file)
    alerts = get_alerts(include_expired=False, db_path=db_file)
    journeys = find_routes(df, "Saddar", "NIPA Chowrangi")
    return stops, stats, alerts, journeys


def test_missing_api_key_shows_friendly_offline_reply(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_api_key_here")
    ready, msg, _ = chatbot.get_gemini_status()
    assert ready is False
    assert "GEMINI_API_KEY" in msg

    stops, stats, alerts, journeys = _sample_data(tmp_path)
    context = chatbot.build_grounding_context(stops, "Saddar", "NIPA Chowrangi", journeys, alerts, stats["by_type"])
    assert "DEMO-B01" in context
    assert "DEMO DATA, NOT VERIFIED" in context

    reply, used_api = chatbot.generate_chat_reply(
        user_message="Saddar se NIPA kaise jaun?",
        chat_history=[],
        language_pref="Roman Urdu",
        grounding_context=context,
        matched_origin="Saddar",
        matched_dest="NIPA Chowrangi",
        journeys=journeys,
        active_alerts=alerts,
    )
    assert used_api is False
    assert "DEMO-B01" in reply
    assert "Saddar se NIPA Chowrangi" in reply


def test_verify_gemini_connection_and_error_sanitization(monkeypatch) -> None:
    fake_secret = "unit-test-fake-secret-value"
    monkeypatch.setenv("GEMINI_API_KEY", fake_secret)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    # API failure must NOT report Online even when key is present
    failing_client = MagicMock()
    failing_client.models.generate_content.side_effect = RuntimeError(
        f"API_KEY_INVALID for key {fake_secret}"
    )
    failing_genai = MagicMock()
    failing_genai.Client.return_value = failing_client
    monkeypatch.setattr(chatbot, "GENAI_SDK_AVAILABLE", True)
    monkeypatch.setattr(chatbot, "genai", failing_genai)

    is_online, code, msg, _ = chatbot.verify_gemini_connection()
    assert is_online is False
    assert code == "invalid_key"
    assert fake_secret not in msg

    # Real non-empty API response reports Online
    ok_client = MagicMock()
    ok_client.models.generate_content.return_value = SimpleNamespace(text="OK")
    ok_genai = MagicMock()
    ok_genai.Client.return_value = ok_client
    monkeypatch.setattr(chatbot, "genai", ok_genai)

    is_online, code, msg, model = chatbot.verify_gemini_connection()
    assert is_online is True
    assert code == "online"
    assert "gemini-3.5-flash-lite" in msg
    assert model == "gemini-3.5-flash-lite"


def test_env_example_and_gitignore_safety() -> None:
    root = Path(__file__).resolve().parent.parent
    env_example = (root / ".env.example").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY=\n" in env_example or env_example.endswith("GEMINI_API_KEY=")
    assert "your_gemini_api_key_here" not in env_example

    gitignore = (root / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore.splitlines()


def test_gemini_settings_fall_back_to_streamlit_secrets(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_MODEL", "")
    monkeypatch.setattr(
        config,
        "_get_streamlit_secret",
        lambda name: {"GEMINI_API_KEY": "cloud-test-key", "GEMINI_MODEL": "cloud-test-model"}.get(name, ""),
    )

    assert config.get_gemini_api_key() == "cloud-test-key"
    assert config.get_gemini_model() == "cloud-test-model"

    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_api_key_here")
    assert config.get_gemini_api_key() == "cloud-test-key"

    monkeypatch.setenv("GEMINI_API_KEY", "local-test-key")
    monkeypatch.setenv("GEMINI_MODEL", "local-test-model")
    assert config.get_gemini_api_key() == "local-test-key"
    assert config.get_gemini_model() == "local-test-model"


def test_gemini_sdk_called_with_grounding_and_roman_urdu_rule(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "unit-test-placeholder-value")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    mock_response = SimpleNamespace(text="DEMO-B01 bus Saddar se NIPA Chowrangi jati hai (DEMO DATA).")
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = mock_response
    mock_genai_module = MagicMock()
    mock_genai_module.Client.return_value = mock_client

    monkeypatch.setattr(chatbot, "GENAI_SDK_AVAILABLE", True)
    monkeypatch.setattr(chatbot, "genai", mock_genai_module)

    stops, stats, alerts, journeys = _sample_data(tmp_path)
    context = chatbot.build_grounding_context(stops, "Saddar", "NIPA Chowrangi", journeys, alerts, stats["by_type"])

    reply, used_api = chatbot.generate_chat_reply(
        user_message="Saddar se NIPA kaise jaun?",
        chat_history=[{"role": "user", "content": "Hi"}],
        language_pref="Roman Urdu",
        grounding_context=context,
        matched_origin="Saddar",
        matched_dest="NIPA Chowrangi",
        journeys=journeys,
        active_alerts=alerts,
    )
    assert used_api is True
    assert "DEMO-B01" in reply
    mock_genai_module.Client.assert_called_once()
    call_kwargs = mock_client.models.generate_content.call_args.kwargs
    assert call_kwargs["model"] == "gemini-3.5-flash-lite"
    assert "DEMO-B01" in call_kwargs["contents"]
    assert "Roman Urdu" in call_kwargs["config"].system_instruction
    assert "NEVER invent" in call_kwargs["config"].system_instruction
