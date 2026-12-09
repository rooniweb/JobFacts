"""Generate the synthetic dataset into data/synth-v1/.

    python scripts/make_dataset.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobfacts import dataset  # noqa: E402

if __name__ == "__main__":
    stats = dataset.write()
    print(json.dumps(stats, indent=2))
    print(f"Written to {dataset.DATA_DIR}")
