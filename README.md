# Karachi Transit AI

[![CI](https://github.com/muhammadbinwajih239/karachi-transit-ai/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/muhammadbinwajih239/karachi-transit-ai/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)

A Karachi-focused public transport journey-planning prototype. The application combines route search, interactive maps, transport information, traffic-alert examples, and an optional Gemini-powered assistant in a Streamlit interface.

> **Data transparency:** This repository currently includes illustrative demo route and alert records. They are not a verified live transport feed. The app does not provide live vehicle tracking, live traffic conditions, confirmed arrival times, or verified fares.

## Features

- **Journey planning:** Find direct and one-transfer journey options from the routes stored in the local database.
- **Interactive maps:** Display route networks and selected journeys with Folium and OpenStreetMap.
- **AI travel assistant:** Ask transport questions in English or Roman Urdu. When configured, the assistant uses the Google Gemini API and application route context; an offline fallback is also provided.
- **Traffic alerts:** View alerts with severity, expiry, and demo/verification labels.
- **Transport information:** Explore available vehicle categories and route information.
- **Data management:** Import and export route CSV data, manage route metadata, and maintain alerts through the admin tools.
- **Automated tests:** Run the app smoke tests and routing, database, and chatbot test suites with pytest.

## Quick start

### 1. Requirements

- Python 3.11 or newer
- pip
- A Google Gemini API key only if you want to use the online AI assistant

### 2. Clone the repository

```bash
git clone https://github.com/muhammadbinwajih239/karachi-transit-ai.git
cd karachi-transit-ai
```

### 3. Create and activate a virtual environment

**Windows PowerShell**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

### 4. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 5. Configure the optional AI assistant

Copy the example environment file:

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
cp .env.example .env
```

Open `.env` and set your own key:

```dotenv
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```

The application can run without a Gemini key using its offline fallback. Never commit `.env`, API keys, passwords, or private credentials.

### 6. Run the application

```bash
streamlit run app.py
```

Streamlit prints a local URL in the terminal. Open that URL in your browser.

## Run tests

Install the project dependencies, then run:

```bash
pytest
```

The test suite covers route finding, database behavior, chatbot fallback/grounding, map rendering, and key Streamlit navigation flows.

## Repository structure

```text
karachi-transit-ai/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   ├── PULL_REQUEST_TEMPLATE.md
│   ├── dependabot.yml
│   └── workflows/
│       └── ci.yml
├── .streamlit/
│   └── config.toml
├── data/
│   ├── alerts_demo.csv
│   ├── buses.csv
│   ├── chinchi.csv
│   ├── coaches.csv
│   └── minibuses.csv
├── docs/
│   └── architecture.md
├── src/
│   ├── chatbot.py
│   ├── config.py
│   ├── database.py
│   ├── importers.py
│   ├── map_view.py
│   ├── route_finder.py
│   ├── stop_matcher.py
│   └── styles.py
├── tests/
│   ├── test_app_smoke.py
│   ├── test_chatbot.py
│   ├── test_database.py
│   └── test_route_finder.py
├── .env.example
├── .gitignore
├── app.py
├── pyproject.toml
└── requirements.txt
```

The SQLite database is created locally under `data/` by the application. Local database files are excluded from Git.

## Data and limitations

The bundled CSV files are demonstration inputs. Their route codes, stop sequences, fares, and alert records must not be presented as official or real-time Karachi transit information. Use verified source data before treating any route, stop, operating status, fare, or alert as factual.

The app's AI assistant is intended to explain information already available to the application. It is not a live transport authority feed and should not be treated as confirmation of current services or road conditions.

## Documentation

- [Architecture overview](docs/architecture.md)
- [Contributing guide](CONTRIBUTING.md)
- [Security policy](SECURITY.md)

## Current project status

This is a prototype/hackathon project. The repository includes application code and automated tests, but its bundled transport records remain demo data. A green CI badge means the automated test workflow passed; it does not certify the accuracy or real-world availability of transport data.
