# Karachi Transit AI

<p align="center">
  <strong>An AI-assisted public transport journey planner for Karachi.</strong><br>
  Explore routes, understand connections, and get travel guidance in English and Roman Urdu.
</p>

<p align="center">
  <a href="https://github.com/muhammadbinwajih239/karachi-transit-ai/actions/workflows/ci.yml">
    <img src="https://github.com/muhammadbinwajih239/karachi-transit-ai/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status">
  </a>
  <img src="https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white" alt="Python 3.11 and 3.12">
  <img src="https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white" alt="Streamlit">
  <img src="https://img.shields.io/badge/AI-Google%20Gemini-8E75B2?logo=googlegemini&logoColor=white" alt="Google Gemini">
  <img src="https://img.shields.io/badge/Maps-OpenStreetMap-7EBC6F?logo=openstreetmap&logoColor=white" alt="OpenStreetMap">
</p>

<p align="center">
  <a href="#overview">Overview</a> ·
  <a href="#features">Features</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#technology-stack">Tech stack</a> ·
  <a href="#run-locally">Run locally</a> ·
  <a href="#deployment">Deployment</a> ·
  <a href="#testing">Testing</a>
</p>

---

## Overview

**Karachi Transit AI** is a public transport journey-planning prototype built to make route information easier to explore and understand. It brings route search, journey maps, transport information, traffic-alert examples, and an optional AI travel assistant into one web application.

The project focuses on a practical problem faced by commuters: finding a possible route between two places can be difficult when information is fragmented, route connections are unclear, or travel guidance is not easy to understand.

The platform lets a user choose an origin and destination, explore available direct, one-transfer, or supported two-transfer journey options, compare journey preferences, view a map of the selected journey, browse route and stop directories, save useful journeys in the browser, and ask transport-related questions in **English or Roman Urdu**.

> **Project status:** This is a working prototype, not a complete or live Karachi transport feed. It includes seven illustrative demo routes, 81 routes from a 2024 academic dataset marked unverified, and 20 SMTA source-published records in locally populated databases. None of the 101 imported route records are independently verified. Read [Data transparency & limitations](#data-transparency--limitations) before using the route information.

### Project at a glance

| | |
|---|---|
| **Project** | Karachi Transit AI |
| **Purpose** | AI-assisted public transport journey planning |
| **Primary users** | Karachi commuters and people exploring local transport routes |
| **Interface** | Streamlit web application |
| **Route search** | Direct, one-transfer, and supported two-transfer options |
| **Languages** | English and Roman Urdu guidance |
| **AI integration** | Google Gemini API, when configured |
| **Mapping** | Folium and OpenStreetMap |
| **Database** | SQLite |

**Live demo:** [Open Karachi Transit AI](https://karachi-transit-ai.streamlit.app/)  

**GitHub Actions:** [Latest CI workflow](https://github.com/muhammadbinwajih239/karachi-transit-ai/actions/workflows/ci.yml) · **Issues:** [Report a bug or request a feature](https://github.com/muhammadbinwajih239/karachi-transit-ai/issues)

**Repository:** [github.com/muhammadbinwajih239/karachi-transit-ai](https://github.com/muhammadbinwajih239/karachi-transit-ai)

---

## Problem statement

Karachi is a large and busy city, and understanding public transport options can be challenging. Commuters may need to compare routes, identify transfer points, understand which stops connect, and make sense of scattered travel information. Language can add another barrier when guidance is not presented in a familiar or accessible way.

## Proposed solution

Karachi Transit AI brings these tasks together in one simple interface. A commuter can select a starting point and destination, explore available direct and one-transfer route options, and visualize the journey on an interactive map. The built-in travel assistant can explain available route information in English or Roman Urdu, using route context from the application when the Gemini API is configured.

The goal is to make transport information easier to explore and understand, while keeping demo, unverified, and verified information clearly distinguished.

---

## Features

### 1. Journey planning

- Select a starting location and destination from the stops available in the local dataset.
- Search for direct, one-transfer, and supported two-transfer journeys.
- Only use shared stop identifiers or independently verified walking transfers as connections. Coordinate-proximity candidates are not treated as pedestrian paths.
- Demo routes are excluded from ordinary passenger journey searches.
- Compare the journey options returned by the route-finding logic.
- View journey details such as route legs, stops, and transfer information.
- Keep fare information transparent: unverified fares are not presented as confirmed prices.

### 2. Interactive maps

- View the stored route network on an interactive map.
- Visualize the selected journey and its stops.
- Inspect pickup, transfer, and destination points where journey data supports them.
- Uses Folium with OpenStreetMap tiles.

### 3. Bilingual AI travel assistant

- Ask transport-related questions in English or Roman Urdu.
- Get explanations based on the stops, route options, and alert context available to the application.
- Uses the official Google GenAI Python SDK to connect to Gemini when an API key is configured.

### 4. Public route and area directories

- Browse real, non-demo routes with route numbers, categories, terminals and ordered stops.
- Open individual route detail pages with source, freshness and coordinate status.
- Search areas and stops by name or alias and navigate to all routes serving a location.
- Use the fare guide to view only fares that are marked verified in SQLite.
- Save routes and journeys in the browser or the local application database.
- Submit route corrections through a passenger moderation form; reports require admin approval and never become verified automatically.
- Includes an offline fallback when the Gemini API is unavailable or no key is configured.
- Sanitizes API errors to avoid exposing credential values in user-facing messages.

### 5. Traffic alerts

- Browse alert records with severity and expiry information.
- Distinguish demo alerts from verified alerts through explicit labels.
- Exclude expired alerts by default, with an option to inspect them.

> The current alert records are examples for demonstrating the interface. They are not live traffic notifications.

### 6. Transport information

- Explore the vehicle categories represented by the application, including BRT, People's Bus, Pink Bus, EV Bus, Double Decker, Coach, Bus, Minibus, and Chinchi.
- Browse route and stop information stored in the local database.
- See demo and verification status rather than assuming every record is official.

### 7. Admin and data management

- Access separate administrative tools from the Transport Information area.
- Import route information from CSV files with validation.
- Import the bundled CC BY 4.0 Habib University / Zenodo dataset.
- Import locally supplied SMTA route pages when available; the official directory is linked for reference, but no redistribution license for cached pages is assumed.
- Export route data for review.
- Manage route metadata and alert records.
- Inspect stored stops and GPS coordinates.

Administrative actions change the local application database. They do not publish new information to a public transport authority.

---

## How it works

1. **Load data:** The application initializes SQLite with demo CSV inputs and imports the bundled CC BY 4.0 Zenodo dataset once when no real routes are present.
2. **Choose locations:** The user selects an origin and destination from the available stops.
3. **Find a journey:** The route-finding module searches stored route records for direct, one-transfer, and supported two-transfer options.
4. **Explore the map:** The mapping module displays the route network or the selected journey.
5. **Ask the assistant:** When Gemini is configured, the chatbot receives application-provided route context to help explain the available information. Without Gemini, the app uses its offline fallback.

### Application flow

```mermaid
flowchart TD
    A[User opens Streamlit app] --> B[SQLite database initialized]
    B --> C[Load routes, stops and alerts]
    C --> D[User selects origin and destination]
    D --> E[Route-finding module]
    E --> F[Direct, one-transfer, and supported two-transfer options]
    F --> G[Journey details and Folium map]
    C --> H[AI travel assistant]
    H --> I{Gemini API configured?}
    I -->|Yes| J[Gemini response using app context]
    I -->|No| K[Offline fallback]
    C --> L[Traffic alerts and transport information]
```

---

## Technology stack

| Area | Technology | Purpose |
|---|---|---|
| Programming language | Python | Core application and business logic |
| Web interface | Streamlit | Interactive multi-page application |
| UI styling | HTML and CSS | Layout, theme, cards, and visual components |
| AI integration | Google Gemini API | Optional bilingual travel assistant |
| Python AI SDK | Google GenAI SDK | Gemini API communication |
| Data processing | Pandas | Route and CSV data handling |
| Database | SQLite | Local persistence for routes, stops, and alerts |
| Interactive maps | Folium | Route and journey map rendering |
| Map data / tiles | OpenStreetMap | Interactive map background |
| Environment variables | python-dotenv | Local environment configuration |
| Testing | pytest | Automated test suite |
| UI smoke tests | Streamlit AppTest | Application navigation and UI checks |
| CI | GitHub Actions | Automated tests on pushes and pull requests |
| Dependency updates | Dependabot | Dependency update pull requests |
| Version control | Git and GitHub | Source control and collaboration |

---

## Application pages

| Page | What it does |
|---|---|
| **Home** | Introduces the platform and provides a starting point for route search. |
| **Plan Your Journey** | Searches direct and supported connecting journeys, applies journey preferences, and explains route legs and transfers. |
| **Bus Routes** | Searches and filters real, non-demo route records and opens individual route details with ordered stops and provenance. |
| **Areas & Stops** | Browses searchable areas and stops, including routes associated with a location. |
| **Fare Guide** | Displays only fares marked verified in the database; unavailable fares are not guessed. |
| **Saved Buses** | Reopens browser-saved routes and journeys; saved data is not synchronized across devices. |
| **Traffic Alerts** | Displays alert records with severity, expiry, and source/verification context. These are not live traffic alerts. |
| **AI Assistant** | Provides English and Roman Urdu transport guidance using application route context when Gemini is configured. |
| **About Us** | Explains the product, data sources, and limitations. |
| **Contact** | Accepts passenger correction reports for admin review. |
| **Transport Information** | Shows transport categories and the separate administrative data-management area. |

---

## Repository structure

The project keeps the Streamlit entry point at the repository root, reusable Python modules inside `src/`, sample CSV inputs inside `data/`, and automated tests inside `tests/`.

```text
karachi-transit-ai/
│
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.yml
│   │   ├── feature_request.yml
│   │   └── config.yml
│   ├── workflows/
│   │   └── ci.yml
│   ├── dependabot.yml
│   └── PULL_REQUEST_TEMPLATE.md
│
├── .streamlit/
│   └── config.toml
│
├── data/
│   ├── alerts_demo.csv
│   ├── buses.csv
│   ├── chinchi.csv
│   ├── coaches.csv
│   └── minibuses.csv
│
├── docs/
│   └── architecture.md
│
├── src/
│   ├── __init__.py
│   ├── chatbot.py
│   ├── config.py
│   ├── database.py
│   ├── importers.py
│   ├── map_view.py
│   ├── route_finder.py
│   ├── stop_matcher.py
│   └── styles.py
│
├── tests/
│   ├── test_app_smoke.py
│   ├── test_chatbot.py
│   ├── test_database.py
│   └── test_route_finder.py
│
├── .env.example
├── .gitignore
├── app.py
├── CONTRIBUTING.md
├── pyproject.toml
├── README.md
├── requirements.txt
└── SECURITY.md
```

### Main modules

| Module | Responsibility |
|---|---|
| `app.py` | Streamlit entry point, page navigation, and UI rendering |
| `src/config.py` | Application paths, environment variables, and vehicle metadata |
| `src/database.py` | SQLite setup, migrations, route/stop/alert operations, and CSV handling |
| `src/route_finder.py` | Direct, one-transfer, and supported two-transfer route search |
| `src/stop_matcher.py` | Stop-name normalization, aliases, and matching |
| `src/map_view.py` | Folium network and journey maps |
| `src/chatbot.py` | Gemini integration, route-grounded context, and offline fallback |
| `src/importers.py` | Import utilities for supported external source formats |
| `src/styles.py` | Application CSS and visual theme |

---

## Run locally

### Prerequisites

- Python **3.11 or 3.12**
- Git
- pip
- A Google Gemini API key is optional. It is only needed for the online AI assistant.

### 1. Clone the repository

```bash
git clone https://github.com/muhammadbinwajih239/karachi-transit-ai.git
cd karachi-transit-ai
```

### 2. Create a virtual environment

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

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure the environment (optional)

Create a local `.env` file from the example.

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
cp .env.example .env
```

Edit `.env` and add your own Gemini API key:

```dotenv
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

Keep this file private. It is excluded by `.gitignore` and must never be committed.

The application can run without a Gemini key; the AI assistant will use its offline fallback.

### 5. Start the application

```bash
streamlit run app.py
```

Open the local URL printed by Streamlit in your browser.

---

## Deployment

The application can be deployed using [Streamlit Community Cloud](https://share.streamlit.io/).

1. Push the project to a GitHub repository.
2. Open Streamlit Community Cloud and sign in with GitHub.
3. Select **Create app**.
4. Choose this repository.
5. Select the branch containing the project files.
6. Set the **Main file path** to `app.py`.
7. Deploy the application.
8. Open the generated public app URL and test all application pages.

**Recommended settings**

| Setting | Value |
|---|---|
| Repository | `muhammadbinwajih239/karachi-transit-ai` |
| Branch | `main` after the project changes are merged |
| Main file path | `app.py` |
| Python version | 3.11 |

### Gemini configuration on a hosted deployment

Configuration reads local environment variables (including `.env`) first, then Streamlit secrets. On Community Cloud, open **App settings → Secrets** and add:

```toml
GEMINI_API_KEY = "your-real-key"
GEMINI_MODEL = "gemini-3.5-flash-lite"
```

Never commit `secrets.toml` or a real key. Gemini remains optional; without a configured key the application uses its offline fallback.

Do not put an API key in this README, in source code, or in a public GitHub file.

---

## Testing

Run the complete test suite from the repository root:

```bash
pytest
```

The tests cover:

- Direct and one-transfer route-finding behavior.
- Reverse route handling and fare-verification rules.
- SQLite initialization, demo data, and CSV import behavior.
- Chatbot grounding and offline fallback behavior.
- Folium map rendering.
- Streamlit page navigation and key UI flows.

### Continuous integration

GitHub Actions runs the test suite on:

- Python 3.11
- Python 3.12

The workflow is triggered by pushes to `main`, pull requests targeting `main`, and manual workflow dispatch. The latest feature commit's CI run completed successfully on 28 December 2026: [view run #18](https://github.com/muhammadbinwajih239/karachi-transit-ai/actions/runs/52223201713).

A passing CI workflow confirms that the automated test suite passed for that commit. It does **not** verify real-world route accuracy or data freshness.

[View GitHub Actions](https://github.com/muhammadbinwajih239/karachi-transit-ai/actions)

---

## Data transparency & limitations

Accuracy matters for transport information. This project deliberately distinguishes application functionality from real-world data verification.

- The built-in route and alert CSVs contain **illustrative demo records** and are not operating transport services.
- The included Habib University dataset (Pasta, Khan & Aslam, 2024; DOI [10.5281/zenodo.13951512](https://doi.org/10.5281/zenodo.13951512)) is licensed **CC BY 4.0** and must be attributed. Its routes are unverified and may be outdated.
- SMTA route records are authority-published, not independently verified. Cached official web pages are not bundled because a redistribution license was not established.
- There are no independently verified operational routes. Minibus and Chinchi coverage is incomplete; do not interpret absence of records as absence of service.
- Coordinate-derived proximity links do not establish pedestrian access and are not used as walking transfers.
- Demo route codes and sample stop sequences must not be treated as official operating routes.
- The project does not currently provide live vehicle GPS tracking.
- The project does not currently connect to a live traffic feed.
- It does not provide confirmed real-time arrivals or schedules.
- Demo fares are not verified fares; unverified amounts must not be represented as confirmed prices.
- Maps visualize the coordinates stored in the dataset. A map does not independently verify that a service currently operates there.
- The AI assistant explains information available to the application. It is not a transport authority and cannot independently confirm current service conditions.

Before using this system for real commuting decisions, replace demo inputs with maintained, credible, and appropriately licensed transport data, then validate routes, coordinates, fares, operating status, and alerts against their sources.

---

## Security

- Never commit `.env`, API keys, tokens, passwords, or private credentials.
- If a key is exposed, revoke or rotate it immediately. Removing the file in a later commit does not remove it from previous Git history.
- Keep local SQLite databases and backups out of Git. Local SQLite may contain passenger search history, favourites, feedback, alerts, or admin edits.
- Streamlit Community Cloud local filesystem storage is not a durable user-data service. Favourites, recent searches, feedback, and local admin edits may be lost when the app instance is replaced. No persistent PostgreSQL/Supabase service is configured.
- Report vulnerabilities privately where possible. See [SECURITY.md](SECURITY.md).

---

## Contributing

Contributions and practical improvements are welcome.

1. Read [CONTRIBUTING.md](CONTRIBUTING.md).
2. Open an issue to describe a bug or proposed feature.
3. Create a focused feature branch.
4. Make the change and add or update tests.
5. Run `pytest`.
6. Open a pull request using the repository template.

Any new transport data must include its source and an honest verification status. Do not label demo or unverified records as official.

---

## Project documentation

- [Architecture overview](docs/architecture.md)
- [Contributing guide](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Issue tracker](https://github.com/muhammadbinwajih239/karachi-transit-ai/issues)
- [Pull requests](https://github.com/muhammadbinwajih239/karachi-transit-ai/pulls)
- [GitHub Actions](https://github.com/muhammadbinwajih239/karachi-transit-ai/actions)

---

## Acknowledgements

- [Streamlit](https://streamlit.io/) for the application framework.
- [Google Gemini](https://ai.google.dev/) for optional AI-powered responses.
- [Folium](https://python-visualization.github.io/folium/) for interactive map rendering.
- [OpenStreetMap](https://www.openstreetmap.org/) for map data and tiles.
- The open-source Python ecosystem for the tools that make this prototype possible.

---

<p align="center">
  <strong>Karachi Transit AI</strong><br>
  Making public transport information easier to explore, understand, and navigate.
</p>
