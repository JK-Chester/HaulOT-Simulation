import json
from pathlib import Path

import pytest

from haulsim.sim import run_scenario

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
FIX = ROOT / "tests" / "fixtures"  # fixed scenarios and graph: config/ changes with the site
SITE = ROOT / "tests" / "fixtures" / "site.geojson"  # fixed graph: the live editor rewrites config/site.geojson


@pytest.fixture
def run(tmp_path):
    def _run(name: str, tag: str = "a", **kw) -> list[dict]:
        out = tmp_path / f"{tag}.jsonl"
        run_scenario(FIX / name, out=out, stdout=False, site=SITE, **kw)
        return [json.loads(line) for line in out.read_text().splitlines()]
    return _run
