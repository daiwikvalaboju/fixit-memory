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


def money_wasted(records):
    """Money spent on repairs that did NOT last (the problem came back). This is what memory saves."""
    return sum(r["cost"] for r in records if r["outcome"] == "came_back")


def flat_stats(records, flats):
    """One row per flat, for the building map: how many repairs, how many came back, money spent."""
    rows = []
    for number, f in flats.items():
        mine = [r for r in records if r["flat"] == number]
        cats = defaultdict(int)
        for r in mine:
            cats[r["category"]] += 1
        rows.append({
            "flat": number, "floor": f["floor"], "water_line": f["water_line"], "tenant": f["tenant"],
            "repairs": len(mine),
            "came_back": sum(r["outcome"] == "came_back" for r in mine),
            "spent": sum(r["cost"] for r in mine),
            "top_problem": max(cats, key=cats.get) if cats else "none",
        })
    return rows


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
    return sorted(alerts, key=lambda a: (-a["failed"], -a["visits"]))   # most failed fixes first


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


# ====================================================================== used by the new pages

def in_period(records, as_of: date, months: int):
    """Only the repairs from the last `months` months (the analysis period chosen in Settings)."""
    since = as_of - timedelta(days=round(months * 30.4))
    return [r for r in records if since <= _d(r["date"]) <= as_of]


def shared_cause_clusters(records, flats, window_days=30, min_flats=3):
    """Finds times when several DIFFERENT flats on the same water line (plumbing) or the same floor
    (electrical) had the same kind of problem within `window_days` of each other.
    Unlike shared_cause_alerts it looks across the whole period, not just the last 30 days."""
    groups = defaultdict(list)
    for r in records:
        f = flats.get(r["flat"])
        if f is None:
            continue
        if r["category"] == "plumbing":
            groups[("water line", f["water_line"], "plumbing")].append(r)
        elif r["category"] == "electrical":
            groups[("floor", f["floor"], "electrical")].append(r)
    clusters = []
    for (kind, value, cat), rs in groups.items():
        rs.sort(key=lambda r: r["date"])
        best = None
        start = 0
        for end in range(len(rs)):        # sliding window over dates
            while _d(rs[end]["date"]) - _d(rs[start]["date"]) > timedelta(days=window_days):
                start += 1
            window = rs[start:end + 1]
            flat_set = {r["flat"] for r in window}
            if len(flat_set) >= min_flats and (best is None or len(flat_set) >= len(best[0])):
                best = (flat_set, window)
        if best:
            flat_set, window = best
            clusters.append({
                "group": f"{kind} {value}", "category": cat, "flats": sorted(flat_set),
                "from": window[0]["date"], "to": window[-1]["date"],
                "came_back": sum(r["outcome"] == "came_back" for r in window),
                "fixes_that_lasted": sorted({r["work_done"] for r in window if r["outcome"] == "fixed"}),
            })
    return sorted(clusters, key=lambda c: -len(c["flats"]))


def best_fixes(records, min_jobs=2):
    """Which kinds of repair work actually last? Grouped by problem type and what the worker did."""
    groups = defaultdict(list)
    for r in records:
        groups[(r["category"], r["work_done"])].append(r)
    rows = []
    for (cat, work), rs in groups.items():
        if len(rs) < min_jobs:
            continue
        lasted = sum(r["outcome"] == "fixed" for r in rs)
        rows.append({"category": cat, "work_done": work, "times_used": len(rs), "lasted": lasted,
                     "success": round(100 * lasted / len(rs))})
    return sorted(rows, key=lambda r: (r["category"], -r["success"], -r["times_used"]))


def monthly_summary(records):
    """Repairs per month: how many lasted, how many came back, and the money spent."""
    months = defaultdict(lambda: {"fixed": 0, "came_back": 0, "cost": 0})
    for r in records:
        m = months[r["date"][:7]]
        m[r["outcome"]] += 1
        m["cost"] += r["cost"]
    return [{"month": k, **v} for k, v in sorted(months.items())]


def worker_details(records, workers):
    """Report card plus repeat rate, average cost and a 'not enough data' flag."""
    rows = []
    for wid, w in workers.items():
        jobs = [r for r in records if r["worker_id"] == wid]
        fixed = sum(r["outcome"] == "fixed" for r in jobs)
        by_cat = defaultdict(lambda: [0, 0])
        for r in jobs:
            by_cat[r["category"]][0] += 1
            by_cat[r["category"]][1] += r["outcome"] == "fixed"
        rows.append({
            "id": wid, "name": w["name"], "trade": w["trade"], "active": bool(w.get("active", 1)),
            "jobs": len(jobs), "lasted": fixed, "came_back": len(jobs) - fixed,
            "success": round(100 * fixed / len(jobs)) if jobs else None,
            "repeat_rate": round(100 * (len(jobs) - fixed) / len(jobs)) if jobs else None,
            "avg_cost": round(sum(r["cost"] for r in jobs) / len(jobs)) if jobs else None,
            "enough_data": len(jobs) >= 3,
            "by_category": {c: {"jobs": n, "success": round(100 * ok / n)} for c, (n, ok) in by_cat.items()},
        })
    return sorted(rows, key=lambda r: (r["trade"], -(r["success"] if r["success"] is not None else -1)))


def replace_candidates(records, min_repairs=2):
    """Flat + problem type combinations repaired again and again (worth a repair-or-replace check)."""
    groups = defaultdict(list)
    for r in records:
        groups[(r["flat"], r["category"])].append(r)
    rows = []
    for (flat, cat), rs in groups.items():
        failed = sum(r["outcome"] == "came_back" for r in rs)
        if len(rs) >= min_repairs and failed >= 1:
            rows.append({"flat": flat, "category": cat, "repairs": len(rs), "came_back": failed,
                         "spent": sum(r["cost"] for r in rs)})
    return sorted(rows, key=lambda r: (-r["came_back"], -r["spent"]))


def repair_vs_replace(records, flat, category, replace_cost):
    """Compares 'keep repairing' with 'replace it', using recorded costs and one clear assumption.

    Facts (recorded): number of repairs, how many came back, total and average cost.
    Estimate: the chance a repair lasts = how often repairs of this kind lasted before
              (this flat if it has 3+ repairs, otherwise the whole building).
              Expected cost of repairing until it lasts = average repair cost / chance it lasts.
    """
    mine = sorted((r for r in records if r["flat"] == flat and r["category"] == category), key=lambda r: r["date"])
    result = {"flat": flat, "category": category, "repairs": mine, "count": len(mine),
              "came_back": sum(r["outcome"] == "came_back" for r in mine),
              "spent": sum(r["cost"] for r in mine), "replace_cost": int(replace_cost)}
    building = [r for r in records if r["category"] == category]
    if len(mine) >= 3:
        basis = f"Flat {flat}'s own {len(mine)} repairs"
        chance = sum(r["outcome"] == "fixed" for r in mine) / len(mine)
    elif len(building) >= 3:
        basis = f"all {len(building)} {category} repairs in the building"
        chance = sum(r["outcome"] == "fixed" for r in building) / len(building)
    else:
        result.update(verdict="not_enough", basis=None, chance=None, avg_cost=None, expected_repair_cost=None)
        return result
    pool = mine or building
    avg = sum(r["cost"] for r in pool) / len(pool)
    expected = avg / max(chance, 0.05)          # never divide by zero; 5% = "almost never lasts"
    replace = expected >= replace_cost or result["came_back"] >= 3
    result.update(verdict="replace" if replace else "repair", basis=basis, chance=chance,
                  avg_cost=round(avg), expected_repair_cost=round(expected))
    return result
