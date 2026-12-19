"""🏠 Dashboard: the building at a glance, what needs attention today, and recent activity."""

import streamlit as st

from .. import ui
from ..db import STATUS_LABEL
from ..insights import money_wasted, monthly_summary, repeat_alerts, replace_candidates, shared_cause_clusters
from .common import flat_label, get_db, link, period_repairs, period_text, today


def render():
    db = get_db()
    s = db.settings()
    flats, workers = db.flats(), db.workers()
    repairs = period_repairs(db)
    complaints = db.complaints()
    open_jobs = [c for c in complaints if c["status"] != "done"]
    repeats = repeat_alerts(repairs, today(), days=s["analysis_months"] * 31, min_visits=s["repeat_min_visits"])

    ui.page_header(f"{s['property_name']}", f"Your building at a glance · figures cover the {period_text(db)}.")

    # ---------------------------------------------------------------- key numbers
    lasted = sum(r["outcome"] == "fixed" for r in repairs)
    rate = round(100 * lasted / len(repairs)) if repairs else None
    c = st.columns(5)
    ui.kpi(c[0], "Flats", len(flats), "in this building")
    ui.kpi(c[1], "Open jobs", len(open_jobs),
           f"{sum(x['priority'] == 'Urgent' for x in open_jobs)} urgent", "warn" if open_jobs else "")
    ui.kpi(c[2], "Repairs completed", len(repairs), period_text(db))
    ui.kpi(c[3], "Fixes that lasted", f"{rate}%" if rate is not None else "—", f"{lasted} of {len(repairs)} repairs",
           "good" if (rate or 0) >= 70 else ("bad" if rate is not None else ""))
    ui.kpi(c[4], "Repeat problems", len(repeats), f"₹{money_wasted(repairs):,} spent on fixes that came back",
           "bad" if repeats else "")

    if not repairs and not complaints:
        st.write("")
        ui.empty_state("🧰", "No repairs recorded yet",
                       "Report your first problem, or load the demo building in Settings to explore FixIt.")
        link("report", "Report a problem", "➕")
        return

    # ---------------------------------------------------------------- needs attention
    left, right = st.columns([3, 2], gap="large")
    with left:
        ui.section("Needs your attention", "Open jobs first, then problems the records show are coming back.", "fact")
        shown = 0
        for job in open_jobs[:4]:
            who = workers.get(job["worker_id"], {}).get("name")
            ui.card(f'<div class="title">{ui.esc(job["id"])} · {ui.esc(flat_label(flats, job["flat"]))}</div>'
                    f'<div class="meta">{ui.esc(job["description"])}</div><div style="margin-top:8px">'
                    f'{ui.pill(job["priority"], ui.PRIORITY_TONE[job["priority"]])}'
                    f'{ui.pill(STATUS_LABEL[job["status"]] + (f" · {who}" if who else ""), ui.STATUS_TONE[job["status"]])}</div>')
            shown += 1
        if open_jobs:
            link("jobs", f"Go to open jobs ({len(open_jobs)})", "🛠️")
        for a in repeats[:3]:
            ui.card(f'<div class="title">🔁 Flat {ui.esc(a["flat"])} keeps needing {ui.esc(a["category"])} repairs</div>'
                    f'<div class="meta">{a["visits"]} visits · {a["failed"]} came back · ₹{a["spent"]:,} spent</div>')
            shown += 1
        clusters = shared_cause_clusters(repairs, flats, s["cluster_days"], s["cluster_min_flats"])
        for cl in clusters[:1]:
            ui.card(f'<div class="title">🔗 {len(cl["flats"])} flats on {ui.esc(cl["group"])} had {ui.esc(cl["category"])} '
                    f'problems within {s["cluster_days"]} days</div>'
                    f'<div class="meta">Flats {ui.esc(", ".join(cl["flats"]))} · {ui.nice_date(cl["from"])} to {ui.nice_date(cl["to"])}. '
                    f'Possibly one shared cause.</div>')
            shown += 1
        if not shown:
            ui.empty_state("✅", "Nothing needs attention", "No open jobs and no repeat problems right now.")
        elif repeats or clusters:
            link("insights", "See all insights", "💡")

    with right:
        ui.section("Worth replacing?", "Items repaired again and again.", "fact")
        cands = replace_candidates(repairs)[:3]
        if not cands:
            st.caption("Nothing has failed repeatedly yet.")
        for cd in cands:
            ui.card(f'<div class="title">Flat {ui.esc(cd["flat"])} · {ui.esc(cd["category"])}</div>'
                    f'<div class="meta">{cd["repairs"]} repairs · {cd["came_back"]} came back · ₹{cd["spent"]:,} spent</div>',
                    "muted")
        if cands:
            link("replace", "Compare repair vs replace", "⚖️")

    # ---------------------------------------------------------------- charts
    if repairs:
        a, b = st.columns([3, 2], gap="large")
        with a:
            ui.section("Repairs each month", "Green = the fix lasted. Red = the problem came back.", "fact")
            st.altair_chart(ui.monthly_chart(monthly_summary(repairs)), width="stretch")
        with b:
            ui.section("Most common problems", "Which kinds of repairs you need most.", "fact")
            st.altair_chart(ui.category_chart(repairs), width="stretch")
    if complaints:
        counts = {STATUS_LABEL[k]: sum(c["status"] == k for c in complaints) for k in STATUS_LABEL}
        a, b = st.columns([2, 3], gap="large")
        with a:
            ui.section("Complaints by status", "Every complaint reported in FixIt.", "fact")
            st.altair_chart(ui.status_chart(counts), width="stretch")
        with b:
            _recent(db, workers, flats)
    else:
        _recent(db, workers, flats)


def _recent(db, workers, flats):
    ui.section("Recent activity", "The latest completed repairs and reported problems.", "fact")
    events = [(r["date"], "✅" if r["outcome"] == "fixed" else "❌",
               f'{flat_label(flats, r["flat"])}: {r["work_done"]} ({workers.get(r["worker_id"], {}).get("name", "?")})')
              for r in db.repairs()[-6:]]
    events += [(c["created_at"][:10], "📝", f'{c["id"]} reported for {flat_label(flats, c["flat"])}: {c["description"]}')
               for c in db.complaints()[-6:]]
    for day, icon, text in sorted(events, reverse=True)[:7]:
        st.markdown(f"{icon} **{ui.nice_date(day)}** · {text}")
