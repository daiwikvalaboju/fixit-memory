"""
The repair LOG: a simple file with one line per finished repair.

WHY WE HAVE BOTH A LOG AND HINDSIGHT MEMORY
- The log is for COUNTING (e.g. "Ravi: 9 of 10 fixes lasted"). Counting must be exact,
  so we do it with plain Python on a plain file.
- Hindsight is for REMEMBERING and REASONING (e.g. "this leak looks like the one in Flat 105
  that turned out to be the pipe"). That is something a file can't do.
"""

import json
from pathlib import Path

from .config import DATA_DIR, RUNTIME_DIR


def load_json(name):
    return json.loads((DATA_DIR / name).read_text())


def load_building():
    """Returns (building info, {flat number: flat details})."""
    building = load_json("building.json")
    return building, {f["flat"]: f for f in building["flats"]}


def load_workers():
    """Returns {worker id: worker details}."""
    return {w["id"]: w for w in load_json("workers.json")}


class RepairLog:
    def __init__(self, path: Path = RUNTIME_DIR / "repairs.jsonl"):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def all(self):
        if not self.path.exists():
            return []
        lines = self.path.read_text().splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def add(self, record: dict):
        with self.path.open("a") as f:
            f.write(json.dumps(record) + "\n")

    def reset(self, records=()):
        """Start the log fresh (used when we load the 4-month history)."""
        self.path.write_text("".join(json.dumps(r) + "\n" for r in records))

    def next_id(self):
        return f"R{len(self.all()) + 1:04d}"
