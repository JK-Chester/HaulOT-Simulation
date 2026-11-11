"""Build the labelled detection datasets in out/datasets/ and refresh the baseline profile.

    python tools/make_datasets.py            # datasets + detections/baseline_profile.json
    python tools/make_datasets.py --evaluate # also score the rules and rewrite docs/security/detection_results.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from detections import datasets
from detections.engine import DEFAULT_PROFILE


def main() -> None:
    out = ROOT / "out" / "datasets"
    paths = datasets.build(out)
    profile = datasets.learn_profile(out / "train")
    DEFAULT_PROFILE.write_text(json.dumps(profile, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(paths)} datasets to {out} and {DEFAULT_PROFILE}")
    if "--evaluate" in sys.argv:
        from detections import evaluate
        evaluate.main(out, ROOT / "docs" / "security" / "detection_results.md")


if __name__ == "__main__":
    main()
