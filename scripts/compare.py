"""Print a Markdown comparison of every report in results/.

    python scripts/compare.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jobfacts.evaluation import markdown_table  # noqa: E402

if __name__ == "__main__":
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "results").glob("report_*.json"))]
    if not reports:
        print("No report in results/. Run scripts/evaluate.py first.")
        raise SystemExit(1)
    print(markdown_table(reports))
