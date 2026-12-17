"""Loads the 4 months of past repairs into the repair log and into Hindsight memory.
Shared by scripts/seed_memory.py, scripts/compare.py and the app's sidebar button."""

from .store import load_json


def load_history(memory, log, flats, workers, history=None):
    history = history if history is not None else load_json("history.json")
    log.reset(history)                       # the log gets exact copies (for counting)
    if memory is not None:
        memory.ensure_bank()
        memory.remember_many([(r, flats[r["flat"]], workers[r["worker_id"]]) for r in history])
    return len(history)
