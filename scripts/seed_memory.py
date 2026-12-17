"""
Step 1 before the demo: load 4 months of repair history into Hindsight.

Run from the project folder:
    python scripts/seed_memory.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so "import fixit" works

from fixit.memory import BuildingMemory  # noqa: E402
from fixit.seed import load_history  # noqa: E402
from fixit.store import RepairLog, load_building, load_workers  # noqa: E402

if __name__ == "__main__":
    _, flats = load_building()
    workers = load_workers()
    memory = BuildingMemory()
    if not memory.is_online():
        sys.exit("Hindsight is not reachable. Start it first (see README, step 2).")
    count = load_history(memory, RepairLog(), flats, workers)
    print(f"Loaded {count} past repairs into bank '{memory.bank_id}'.")
