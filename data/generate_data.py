"""
Generates realistic (synthetic) data for one apartment building.

WHY THIS FILE EXISTS
The problem statement says "the #1 thing that will make your project look real is the data".
So we create a building with 50 flats, 6 workers and 6 months of complaints.

THE KEY IDEA (read this before changing anything)
Every complaint has a HIDDEN root cause (e.g. "pipe_joint" vs "tap_washer").
- The agent NEVER sees the hidden cause. It only sees what a real manager sees:
  the tenant's words, which worker went, what the worker wrote, and whether the problem came back.
- The hidden cause + each worker's skill decide whether a fix lasts.
So if the agent learns "Suresh's leak fixes on Water Line 2 keep failing", it learned that from
the history, exactly like a real manager would. Nothing is hardcoded into the agent.

Files written:
  building.json        flats (floor, water line, geyser install year, tenant)
  workers.json         workers (trade, visit cost)
  history.json         Jun-Sep 2026: past repairs WITH outcomes  -> loaded into memory
  new_complaints.json  Oct-Nov 2026: new complaints WITHOUT outcomes -> used for the demo/compare
  truth.json           hidden causes for every complaint -> ONLY the simulator reads this

Run:  python data/generate_data.py
"""

import json
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parent
rng = random.Random(42)  # fixed seed: everyone in the team gets the same data

# ---------------------------------------------------------------- building
TENANTS = [
    "Aarav Sharma", "Priya Reddy", "Karthik Iyer", "Sneha Patel", "Rohit Verma", "Ananya Rao",
    "Vikram Singh", "Divya Nair", "Arjun Mehta", "Kavya Menon", "Sai Teja", "Meera Joshi",
    "Rahul Gupta", "Pooja Kulkarni", "Aditya Kapoor", "Lavanya Krishnan", "Nikhil Jain",
    "Swathi Goud", "Harsha Vardhan", "Deepika Pillai", "Manoj Yadav", "Ishita Bose",
    "Pranav Desai", "Keerthi Chowdary", "Siddharth Rao", "Bhavana Shetty", "Gautam Malhotra",
    "Ritika Agarwal", "Abhishek Naidu", "Shruti Hegde", "Varun Saxena", "Nandini Murthy",
    "Kiran Kumar", "Tanvi Bhatt", "Ajay Prasad", "Sravani Reddy", "Mohit Arora", "Anjali Das",
    "Rakesh Varma", "Pallavi Sinha", "Yash Thakur", "Gayatri Rao", "Sandeep Mishra",
    "Revathi Subramanian", "Naveen Goud", "Aishwarya Iyer", "Chaitanya Reddy", "Megha Rathi",
    "Tarun Bhatia", "Sowmya Raghavan",
]

flats = []
for floor in range(1, 6):
    for unit in range(1, 11):
        number = f"{floor}{unit:02d}"
        flats.append({
            "flat": number,
            "floor": floor,
            # Flats stacked on top of each other (102, 202, 302...) share one vertical water line.
            "water_line": unit,
            "geyser_installed": rng.choice([2019, 2020, 2021, 2022, 2023]),
            "tenant": TENANTS[len(flats)],
        })
by_flat = {f["flat"]: f for f in flats}
# Two flats have very old geysers (hidden fact the agent must discover).
by_flat["205"]["geyser_installed"] = 2015
by_flat["408"]["geyser_installed"] = 2016

workers = [
    {"id": "W1", "name": "Ravi Kumar", "trade": "plumber", "visit_cost": 700},
    {"id": "W2", "name": "Suresh Babu", "trade": "plumber", "visit_cost": 450},
    {"id": "W3", "name": "Imran Khan", "trade": "electrician", "visit_cost": 650},
    {"id": "W4", "name": "Naresh Goud", "trade": "electrician", "visit_cost": 400},
    {"id": "W5", "name": "Lakshmi Devi", "trade": "appliance technician", "visit_cost": 600},
    {"id": "W6", "name": "Prakash Rao", "trade": "carpenter", "visit_cost": 500},
]

# ---------------------------------------------------------------- hidden world rules
# Chance that a worker's fix LASTS for a hidden cause. The agent never sees this table.
SKILL = {
    "tap_washer":   {"W1": 0.90, "W2": 0.85},
    "pipe_joint":   {"W1": 0.85, "W2": 0.15},   # Suresh only ever changes the tap
    "drain_block":  {"W1": 0.85, "W2": 0.80},
    "main_valve":   {"W1": 0.80, "W2": 0.10},   # Suresh never checks the line's main valve
    "mcb_faulty":   {"W3": 0.90, "W4": 0.85},
    "overload":     {"W3": 0.85, "W4": 0.20},   # Naresh just swaps the MCB
    "socket_loose": {"W3": 0.90, "W4": 0.90},
    "thermostat":   {"W5": 0.85, "W4": 0.50},
    "old_geyser":   {"W5": 0.20, "W4": 0.10},   # repairing a very old geyser rarely lasts...
    "door_lock":    {"W6": 0.90},
}
REPLACE_SUCCESS = 0.95  # ...but replacing it almost always works
GEYSER_REPLACE_COST = 9500

CATEGORY_OF = {
    "tap_washer": "plumbing", "pipe_joint": "plumbing", "drain_block": "plumbing",
    "main_valve": "plumbing", "mcb_faulty": "electrical", "overload": "electrical",
    "socket_loose": "electrical", "thermostat": "appliance", "old_geyser": "appliance",
    "door_lock": "carpentry",
}

# What the TENANT says (never names the cause directly; some clues, like real life).
TENANT_WORDS = {
    "tap_washer": ["Bathroom tap keeps dripping even when fully closed",
                   "Kitchen tap leaking, can't close it properly"],
    "pipe_joint": ["Water leaking under the bathroom sink",
                   "Wall next to the bathroom is wet and paint is peeling",
                   "Damp patch spreading on the bedroom wall near the bathroom"],
    "drain_block": ["Bathroom drain blocked, water standing on the floor",
                    "Kitchen sink not draining"],
    "main_valve": ["Very low water pressure in all taps since morning",
                   "Water comes very slowly in bathroom and kitchen"],
    "mcb_faulty": ["Power keeps tripping even when only lights are on",
                   "MCB trips randomly at night"],
    "overload": ["Power trips whenever the AC and geyser run together",
                 "MCB trips when we use the microwave and AC at the same time"],
    "socket_loose": ["Kitchen socket is loose and sparks when plugging in"],
    "thermostat": ["Geyser water is only lukewarm", "Geyser not heating properly"],
    "old_geyser": ["Geyser not heating water at all", "Geyser making noise and water is cold"],
    "door_lock": ["Main door lock is jammed", "Balcony door does not lock"],
}


def worker_note(worker_id, cause, replaced):
    """What the WORKER writes after the job (depends on who went and what they did)."""
    if replaced:
        return "Old geyser removed and replaced with a new unit."
    if worker_id == "W1":
        return {
            "tap_washer": "Replaced tap cartridge.",
            "pipe_joint": "Opened wall panel, found corroded pipe joint, replaced the pipe section.",
            "drain_block": "Cleared drain blockage with drain snake.",
            "main_valve": "Flat valve was fine. Found the water line's main valve on the terrace "
                          "partly blocked and cleaned it.",
        }[cause]
    if worker_id == "W2":
        return "Cleared the drain." if cause == "drain_block" else "Replaced tap washer and tightened the fitting."
    if worker_id == "W3":
        return {
            "mcb_faulty": "MCB was faulty, replaced it.",
            "overload": "Circuit overloaded. Moved geyser to a separate circuit.",
            "socket_loose": "Replaced loose socket.",
        }[cause]
    if worker_id == "W4":
        if cause == "socket_loose":
            return "Replaced loose socket."
        if CATEGORY_OF[cause] == "appliance":
            return "Replaced geyser heating element."
        return "Replaced the MCB."
    if worker_id == "W5":
        return "Repaired geyser: replaced element and thermostat."
    return "Repaired and oiled the lock."


def visit_cost(worker_id, cause, replaced, r):
    base = next(w["visit_cost"] for w in workers if w["id"] == worker_id)
    if replaced:
        return base + GEYSER_REPLACE_COST
    if worker_id == "W1" and cause == "pipe_joint":
        return base + r.choice([1200, 1500, 1800])  # pipe section costs extra
    return base + r.choice([0, 100, 200, 300])


# ---------------------------------------------------------------- choose causes
def pick_cause(flat):
    """Hidden building facts live here (the agent has to discover them from history)."""
    f = by_flat[flat]
    roll = rng.random()
    if roll < 0.45:  # plumbing
        if f["water_line"] == 2 and rng.random() < 0.8:
            return "pipe_joint"            # Water Line 2 has old, corroding pipes
        return rng.choices(["tap_washer", "pipe_joint", "drain_block"], [0.6, 0.15, 0.25])[0]
    if roll < 0.70:  # electrical
        if f["floor"] == 4 and rng.random() < 0.7:
            return "overload"              # floor 4 wiring is weak
        return rng.choices(["mcb_faulty", "overload", "socket_loose"], [0.5, 0.2, 0.3])[0]
    if roll < 0.88:  # appliance (geyser)
        return "old_geyser" if f["geyser_installed"] <= 2016 else "thermostat"
    return "door_lock"


def base_complaints(start, end, per_month):
    """Random everyday complaints. Flats with hidden problems complain a bit more (like real life)."""
    out = []
    month_start = start
    weighted_flats = [f["flat"] for f in flats] + ["205", "408", "302", "202", "402"]
    while month_start <= end:
        next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        month_end = min(end, next_month - timedelta(days=1))
        for _ in range(per_month):
            d = month_start + timedelta(days=rng.randint(0, (month_end - month_start).days))
            flat = rng.choice(weighted_flats)
            out.append({"date": d, "flat": flat, "cause": pick_cause(flat)})
        month_start = next_month
    return out


def line_event(event_day, line, floors):
    """Main valve of one water line blocks -> several flats on that line complain within days."""
    return [{"date": event_day + timedelta(days=i % 3), "flat": f"{fl}{line:02d}", "cause": "main_valve"}
            for i, fl in enumerate(floors)]


def manager_pick(cause):
    """How the human manager chose workers BEFORE the agent existed: mostly cheapest / random."""
    cat = CATEGORY_OF[cause]
    if cat == "plumbing":
        return rng.choices(["W1", "W2"], [0.4, 0.6])[0]
    if cat == "electrical":
        return rng.choices(["W3", "W4"], [0.45, 0.55])[0]
    if cat == "appliance":
        return rng.choices(["W5", "W4"], [0.6, 0.4])[0]
    return "W6"


def fix_lasts(worker_id, cause, replaced, roll):
    if replaced:
        return roll < REPLACE_SUCCESS
    return roll < SKILL[cause].get(worker_id, 0.05)


def build_history():
    seeds = base_complaints(date(2026, 6, 1), date(2026, 9, 30), per_month=20)
    seeds += line_event(date(2026, 7, 18), line=7, floors=[3, 4, 5])
    seeds += line_event(date(2026, 9, 9), line=7, floors=[2, 4, 5])

    records, causes = [], {}
    queue = [(s["date"], s["flat"], s["cause"], 0) for s in seeds]
    while queue:
        queue.sort(key=lambda x: x[0])
        d, flat, cause, attempt = queue.pop(0)
        if d > date(2026, 9, 30):
            continue
        worker = manager_pick(cause)
        replaced = cause == "old_geyser" and rng.random() < 0.1
        lasted = fix_lasts(worker, cause, replaced, rng.random())
        rid = f"R{len(records) + 1:04d}"
        words = rng.choice(TENANT_WORDS[cause])
        if attempt > 0:
            words = f"Same problem again: {words[0].lower()}{words[1:]}"
        records.append({
            "id": rid,
            "date": d.isoformat(),
            "flat": flat,
            "category": CATEGORY_OF[cause],
            "description": words,
            "worker_id": worker,
            "work_done": worker_note(worker, cause, replaced),
            "cost": visit_cost(worker, cause, replaced, rng),
            "outcome": "fixed" if lasted else "came_back",
        })
        causes[rid] = cause
        if not lasted and attempt < 3:
            queue.append((d + timedelta(days=rng.randint(6, 20)), flat, cause, attempt + 1))
    return records, causes


def build_new_complaints():
    seeds = base_complaints(date(2026, 10, 1), date(2026, 11, 30), per_month=18)
    seeds += line_event(date(2026, 11, 3), line=7, floors=[1, 3, 5])
    seeds.sort(key=lambda c: c["date"])
    complaints, causes = [], {}
    for i, s in enumerate(seeds, 1):
        cid = f"C{i:04d}"
        complaints.append({
            "id": cid,
            "date": s["date"].isoformat(),
            "flat": s["flat"],
            "category": CATEGORY_OF[s["cause"]],
            "description": rng.choice(TENANT_WORDS[s["cause"]]),
        })
        causes[cid] = s["cause"]
    return complaints, causes


if __name__ == "__main__":
    history, hist_causes = build_history()
    new, new_causes = build_new_complaints()
    building = {"name": "Green Meadows Residency", "city": "Gachibowli, Hyderabad", "flats": flats}

    def dump(name, obj):
        (OUT / name).write_text(json.dumps(obj, indent=2))

    dump("building.json", building)
    dump("workers.json", workers)
    dump("history.json", history)
    dump("new_complaints.json", new)
    dump("truth.json", {
        "note": "HIDDEN. Only scripts/compare.py (the simulator) may read this. Never show it to the agent.",
        "skill": SKILL, "replace_success": REPLACE_SUCCESS, "replace_cost": GEYSER_REPLACE_COST,
        "causes": {**hist_causes, **new_causes},
    })
    came_back = sum(r["outcome"] == "came_back" for r in history)
    print(f"history: {len(history)} repairs ({came_back} came back) | new complaints: {len(new)}")
