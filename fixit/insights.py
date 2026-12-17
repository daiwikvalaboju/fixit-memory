"""
Patterns, early warnings and the worker report card.

HOW THE WORK IS SPLIT
- Python FINDS the patterns from the repair log (exact counting; never makes numbers up).
- Hindsight `reflect` EXPLAINS them using everything it remembers (see app.py, "Ask the agent").
"""

from collections import defaultdict
from datetime import date, timedelta


def _d(s):
    return date.fromisoformat(s)


def worker_success_rates(records):
    """{worker_id: fraction of jobs where the fix lasted}"""
    done, fixed = defaultdict(int), defaultdict(int)
    for r in records:
        done[r["worker_id"]] += 1
        fixed[r["worker_id"]] += r["outcome"] == "fixed"
    return {w: fixed[w] / done[w] for w in done}


def report_card(records, workers):
    """One row per worker, best first."""
    rows = []
    for wid, w in workers.items():
        jobs = [r for r in records if r["worker_id"] == wid]
        if not jobs:
            continue
        fixed = sum(r["outcome"] == "fixed" for r in jobs)
        rows.append({
            "Worker": w["name"], "Trade": w["trade"], "Jobs": len(jobs),
            "Fix lasted": fixed, "Came back": len(jobs) - fixed,
            "Success %": round(100 * fixed / len(jobs)),
            "Total cost (Rs)": sum(r["cost"] for r in jobs),
        })
    return sorted(rows, key=lambda r: (r["Trade"], -r["Success %"]))


def repeat_alerts(records, as_of: date, days=90, min_visits=3):
    """EARLY WARNING: same flat + same kind of problem, again and again."""
    since = as_of - timedelta(days=days)
    groups = defaultdict(list)
    for r in records:
        if since <= _d(r["date"]) <= as_of:
            groups[(r["flat"], r["category"])].append(r)
    alerts = []
    for (flat, cat), visits in groups.items():
        if len(visits) >= min_visits:
            failed = sum(v["outcome"] == "came_back" for v in visits)
            alerts.append({
                "flat": flat, "category": cat, "visits": len(visits), "failed": failed,
                "spent": sum(v["cost"] for v in visits),
                "message": f"Flat {flat}: {len(visits)} {cat} visits in {days} days "
                           f"({failed} came back), Rs {sum(v['cost'] for v in visits)} spent.",
            })
    return sorted(alerts, key=lambda a: -a["visits"])


def shared_cause_alerts(records, flats, as_of: date, days=30, min_flats=3):
    """PATTERN ACROSS FLATS: several flats on the same water line (plumbing) or the same floor
    (electrical) with the same kind of problem in a short time -> probably one shared cause."""
    since = as_of - timedelta(days=days)
    groups = defaultdict(set)
    for r in records:
        if not since <= _d(r["date"]) <= as_of:
            continue
        flat = flats[r["flat"]]
        if r["category"] == "plumbing":
            groups[("water line", flat["water_line"], "plumbing")].add(r["flat"])
        elif r["category"] == "electrical":
            groups[("floor", flat["floor"], "electrical")].add(r["flat"])
    alerts = []
    for (kind, value, cat), flat_set in groups.items():
        if len(flat_set) >= min_flats:
            listed = ", ".join(sorted(flat_set))
            alerts.append({
                "group": f"{kind} {value}", "category": cat, "flats": sorted(flat_set),
                "message": f"{len(flat_set)} flats on {kind} {value} ({listed}) had {cat} problems "
                           f"in the last {days} days - check for one shared cause.",
            })
    return sorted(alerts, key=lambda a: -len(a["flats"]))
