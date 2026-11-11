# Setup on a new computer

Needs Python 3.11+ and a browser with internet access (the 3D page loads Three.js from the jsDelivr CDN).

macOS / Linux:

    python3 -m venv .venv && source .venv/bin/activate
    pip install -e '.[dev]'
    python -m haulsim live config/scenario_xl.yaml --speed 5

Windows (PowerShell):

    py -m venv .venv; .venv\Scripts\activate
    pip install -e ".[dev]"
    python -m haulsim live config/scenario_xl.yaml --speed 5

Then open http://localhost:8765/viewer/3d.html

- `pytest` should report 23 passed.
- Site data: config/site_xl.geojson (rebuilt by `python tools/make_xl_site.py`; the 3D editor's Apply writes to it).
- Scenario: config/scenario_xl.yaml (trucks, safe distances: min_gap_m, headway_s, queue_gap_m).
- If the browser shows an old page, add ?v=2 to the address.
