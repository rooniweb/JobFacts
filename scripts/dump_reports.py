"""Print every report in results/ (without failure examples) and the adapter training config,
one compact JSON line each, so they can be copied back into the repository from a notebook."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

if __name__ == "__main__":
    for p in sorted((ROOT / "results").glob("report_*.json")):
        report = json.loads(p.read_text(encoding="utf-8"))
        report.pop("failures", None)
        print(f"=== {p.name} ===")
        print(json.dumps(report, separators=(",", ":"), ensure_ascii=False))
    for p in sorted((ROOT / "adapters").glob("*/training_config.json")):
        print(f"=== {p.relative_to(ROOT)} ===")
        print(json.dumps(json.loads(p.read_text(encoding="utf-8")), separators=(",", ":")))
    sys.stdout.flush()
