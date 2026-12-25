# Architecture overview

Karachi Transit AI is a Streamlit application organized into a UI entry point, reusable Python modules, local demo datasets, and automated tests.

## Main flow

1. `app.py` configures Streamlit, initializes the local database, loads route/stop/alert information, and renders the application pages.
2. `src/config.py` centralizes environment loading, application paths, vehicle metadata, and Gemini configuration.
3. `src/database.py` manages SQLite persistence, route/stop records, alerts, CSV validation, and data statistics.
4. `src/route_finder.py` builds direct and one-transfer journey options from route records.
5. `src/stop_matcher.py` normalizes stop names and supports alias/fuzzy matching.
6. `src/map_view.py` creates Folium maps for route networks and selected journeys.
7. `src/chatbot.py` prepares route-grounded context and connects to the Gemini SDK when configured, with a fallback path when the service is unavailable.
8. `src/importers.py` contains data import utilities for supported source formats.
9. `src/styles.py` holds the Streamlit CSS theme.

## Data locations

- `data/*.csv`: bundled route and alert demonstration inputs.
- `data/*.db`: local SQLite database generated/updated at runtime; ignored by Git.
- `.env`: local optional configuration; ignored by Git.
- `.streamlit/config.toml`: Streamlit theme and server settings.

## Testing

Tests live under `tests/` and are configured through `pyproject.toml`. The CI workflow installs the declared dependencies and runs pytest on pull requests and pushes to `main`.

## Important boundary

The bundled CSV data is illustrative and marked as demo/unverified. Neither the AI assistant nor the map layer turns those records into live transit information. Real-time tracking, verified timetables, official fares, and current traffic require independently sourced and maintained integrations.
