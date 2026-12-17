"""
THE PROOF: run Oct-Nov complaints through the agent twice - memory OFF, then memory ON -
and count how many repeat visits each one causes.

HOW IT STAYS FAIR
- A simulator plays "the real world". It reads the hidden causes (data/truth.json) and each
  worker's hidden skill, and decides if a fix lasts. The AGENT NEVER SEES THIS FILE.
- Both runs face the same luck: the dice roll for "complaint C0012, attempt 1" is the same
  number in both runs (seeded by the complaint id).
- If a fix fails, the problem comes back 6-20 days later as a new complaint (max 3 repeats).
- We report whatever numbers come out. Don't edit the results.

Run from the project folder:
    python scripts/compare.py               # full run (about 40+ complaints per mode)
    python scripts/compare.py --limit 10    # quick test
    python scripts/compare.py --skip-seed   # memory-ON bank already loaded from an earlier run
"""

import argparse
import json
import random
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "data"))

from generate_data import worker_note  # noqa: E402  (same worker notes as the history)

from fixit.config import RUNTIME_DIR, settings  # noqa: E402
from fixit.seed import load_history  # noqa: E402
from fixit.store import RepairLog, load_building, load_json, load_workers  # noqa: E402

END_DATE = date(2026, 12, 31)
MAX_REPEATS = 3


def simulate(agent, complaints, truth, workers, learn, sleep=0.0, on_step=None):
    """Plays the real world. Returns totals + one row per visit."""
    skill, causes = truth["skill"], truth["causes"]
    queue = [(c["date"], c["id"], 0, c) for c in complaints]
    visits = []
    unresolved = 0
    while queue:
        queue.sort(key=lambda x: (x[0], x[1], x[2]))
        _, root_id, attempt, complaint = queue.pop(0)
        cause = causes[root_id]

        answer = agent.suggest(complaint, use_memory=learn)
        s = answer.suggestion
        replaced = s.replace_instead_of_repair and complaint["category"] == "appliance"

        roll = random.Random(f"{root_id}-{attempt}").random()       # same luck in both runs
        chance = truth["replace_success"] if replaced else skill[cause].get(s.worker_id, 0.05)
        lasted = roll < chance

        cost = workers[s.worker_id]["visit_cost"]
        cost += truth["replace_cost"] if replaced else (1500 if (s.worker_id == "W1" and cause == "pipe_joint") else 0)
        outcome = "fixed" if lasted else "came_back"
        agent.record_result(complaint, s.worker_id, worker_note(s.worker_id, cause, replaced),
                            outcome, cost, learn=learn)

        visits.append({"complaint": root_id, "attempt": attempt, "date": complaint["date"],
                       "flat": complaint["flat"], "worker": s.worker_id, "replaced": replaced,
                       "outcome": outcome, "cost": cost, "memories": len(answer.memories),
                       "fallback": answer.fallback})
        if on_step:
            on_step(visits[-1])

        if not lasted:
            if attempt < MAX_REPEATS:
                back = date.fromisoformat(complaint["date"]) + timedelta(
                    days=random.Random(f"{root_id}-{attempt}-gap").randint(6, 20))
                if back <= END_DATE:
                    again = dict(complaint, date=back.isoformat(),
                                 description="Same problem again: " + complaint["description"].split(": ")[-1])
                    queue.append((again["date"], root_id, attempt + 1, again))
                    continue
            unresolved += 1
        if sleep:
            time.sleep(sleep)   # stay under the Groq free-tier rate limit

    return {
        "complaints": len(complaints),
        "total_visits": len(visits),
        "repeat_visits": sum(v["attempt"] > 0 for v in visits),
        "fixes_that_failed": sum(v["outcome"] == "came_back" for v in visits),
        "still_unresolved": unresolved,
        "total_cost": sum(v["cost"] for v in visits),
        "visits": visits,
    }


def main():
    from fixit.agent import FixItAgent
    from fixit.llm import GroqLLM
    from fixit.memory import BuildingMemory

    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=0, help="only the first N complaints")
    p.add_argument("--skip-seed", action="store_true")
    p.add_argument("--sleep", type=float, default=2.0, help="seconds between LLM calls")
    args = p.parse_args()

    _, flats = load_building()
    workers = load_workers()
    complaints = load_json("new_complaints.json")
    complaints = complaints[:args.limit] if args.limit else complaints
    truth = load_json("truth.json")
    llm = GroqLLM()
    results = {}

    for mode in ("memory_off", "memory_on"):
        print(f"\n=== {mode} ===")
        log = RepairLog(RUNTIME_DIR / f"compare_{mode}.jsonl")
        memory = None
        if mode == "memory_on":
            memory = BuildingMemory(bank_id=f"{settings.bank_id}-eval")
            if not memory.is_online():
                sys.exit("Hindsight is not reachable.")
        if mode == "memory_off" or args.skip_seed:
            log.reset(load_json("history.json"))
        else:
            print("Loading history into the eval memory bank...")
            load_history(memory, log, flats, workers)

        agent = FixItAgent(llm, memory, flats, workers, log)
        step = lambda v: print(f"{v['date']} {v['complaint']} try{v['attempt']} flat {v['flat']} "
                               f"-> {v['worker']}{' (replace)' if v['replaced'] else ''}: {v['outcome']}")
        results[mode] = simulate(agent, complaints, truth, workers, learn=(mode == "memory_on"),
                                 sleep=args.sleep, on_step=step)

    out = ROOT / "eval" / "results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2))
    print("\n                    memory OFF   memory ON")
    for key in ("total_visits", "repeat_visits", "still_unresolved", "total_cost"):
        print(f"{key:<20}{results['memory_off'][key]:>10}{results['memory_on'][key]:>12}")
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()
