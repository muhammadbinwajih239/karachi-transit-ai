# Karachi Transit AI

**Your Intelligent Local Transport & Journey Assistant**

Karachi Transit AI is a Python-based prototype designed to help Karachi commuters explore public-transport journey options through a simple web interface and a bilingual AI assistant.

The application combines a local transport database, a custom route-finding engine, interactive maps, road-alert records, and Google Gemini API integration.

> **Prototype notice:** Transport coverage is currently limited. Some bundled records may be sample/demo data and are not verified for real-world travel. The application does not provide live vehicle tracking or a live traffic feed.

## Features

- **Journey planning:** Search available direct and transfer-based routes in the application's transport database.
- **Local transport categories:** Data structure supports buses, minibuses, coaches, and Chinchi services where records are available.
- **Interactive map:** Folium maps with OpenStreetMap tiles for visualizing available route and stop information.
- **AI travel assistant:** Google Gemini integration for natural-language explanations in English and Roman Urdu, grounded in the route data supplied by the application.
- **Traffic alerts:** Displays alert records stored in the application. It is not connected to a live traffic feed.
- **Transport information and admin tools:** Review and manage route, stop, alert, and CSV data.

## Technology Stack

- Python
- Streamlit
- SQLite
- Pandas
- Folium and OpenStreetMap
- Google GenAI SDK / Gemini API
- Pytest

## Project Structure

The application source is organized around the following modules (the project files will be added to this repository):

```text
karachi-transit-ai/
├── app.py
├── requirements.txt
├── README.md
├── DEPLOYMENT.md
├── .env.example
├── .gitignore
├── .streamlit/
│   └── config.toml
├── src/
│   ├── config.py
│   ├── database.py
│   ├── route_finder.py
│   ├── chatbot.py
│   ├── map_view.py
│   └── styles.py
├── data/
└── tests/
```

## Run Locally

1. Install Python (use a version supported by the dependencies in `requirements.txt`).
2. Clone this repository:

   ```bash
   git clone https://github.com/muhammadbinwajih239/karachi-transit-ai.git
   cd karachi-transit-ai
   ```

3. Create and activate a virtual environment:

   **Windows PowerShell**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   **macOS / Linux**
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   ```

4. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

5. Create a local `.env` file using `.env.example` as a template and add your own Gemini API key. Never commit `.env`.

6. Start the application:

   ```bash
   streamlit run app.py
   ```

## Gemini API Configuration

Create a Gemini API key through [Google AI Studio](https://aistudio.google.com/apikey).

For local development, put the key in the root-level `.env` file:

```env
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```

Do not paste API keys into source code, README files, screenshots, issues, or commits.

For Streamlit Community Cloud, configure the same values in the app's **Settings → Secrets** section. See [DEPLOYMENT.md](DEPLOYMENT.md).

## Data Quality and Limitations

- Route results depend on the records present in the local database.
- A missing route means the current database does not contain a matching path; it does not prove that no real-world service exists.
- Do not assume that sample routes, fares, stop sequences, or alert examples represent current operating conditions.
- Do not treat old datasets or third-party map content as independently verified current service information.
- No live GPS tracking, live traffic feed, or guaranteed real-time arrival estimates are provided.
- Before using a route for a real journey, verify it with the transport operator or a current authoritative source.

## Testing

When the test suite is included, run:

```bash
python -m pytest -v
```

## Data Attribution

Any third-party transport dataset included in the project should retain its original author, source URL/DOI, publication date, and license. Check the license and attribution requirements before redistributing source data.

## Project Status

This is a hackathon prototype. The codebase and transport dataset may evolve as additional source-backed records are collected, checked, and imported.

## Author

Built for CodeStorm Karachi 2026.
