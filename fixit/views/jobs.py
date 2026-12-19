"""🛠️ Open jobs: assign workers and record whether each repair worked (this is how FixIt learns)."""

import streamlit as st

from .. import ui
from ..config import log
from ..db import CATEGORY_LABEL, STATUS_LABEL, DataError
from .common import flash, flat_label, get_db, link, make_agent, today


def render():
    db = get_db()
    flats, workers = db.flats(), db.workers()
    ui.page_header("Open jobs",
                   "Every complaint that isn't finished yet. When a worker has done the job, record what they did "
                   "and whether it fixed the problem. FixIt learns from every result.")
    jobs = db.complaints(statuses=["open", "assigned"])
    if not jobs:
        ui.empty_state("🎉", "No open jobs", "Everything reported has been completed.")
        link("report", "Report a problem", "➕")
        return

    a, b = st.columns([1, 3])
    show = a.selectbox("Show", ["All open jobs", STATUS_LABEL["open"], STATUS_LABEL["assigned"]])
    status_key = {v: k for k, v in STATUS_LABEL.items()}.get(show)
    if status_key:
        jobs = [j for j in jobs if j["status"] == status_key]
    b.caption(f"\n\n{len(jobs)} job(s) · urgent jobs are listed first.")

    for job in jobs:
        who = workers.get(job["worker_id"], {}).get("name")
        title = (f'{job["id"]} · {flat_label(flats, job["flat"])} · {job["category"].title()} · '
                 f'{job["priority"]}{" · " + who if who else ""}')
        with st.expander(("🔴 " if job["priority"] == "Urgent" else "") + title, expanded=len(jobs) <= 3):
            st.markdown(f'"{job["description"]}"')
            st.caption(f'{CATEGORY_LABEL.get(job["category"], job["category"])} · reported {ui.nice_date(job["date"])} · '
                       f'status: {STATUS_LABEL[job["status"]]}')
            adv = job["advice"] or {}
            if adv.get("worker_id") in workers:
                st.markdown(f'🤖 **FixIt suggested** {workers[adv["worker_id"]]["name"]}: {adv["what_to_check"]}')
            if job["status"] == "open":
                _assign(db, job, workers)
            else:
                _record_result(db, job, workers)


def _assign(db, job, workers):
    active = [w for w in workers.values() if w["active"]]
    if not active:
        st.warning("You have no active workers. Add one in Settings.")
        return
    ids = [w["id"] for w in sorted(active, key=lambda w: w["name"])]
    suggested = (job["advice"] or {}).get("worker_id")
    with st.form(f"assign_{job['id']}"):
        wid = st.selectbox("Who will do it?", ids, index=ids.index(suggested) if suggested in ids else 0,
                           format_func=lambda i: f'{workers[i]["name"]} ({workers[i]["trade"]})')
        if st.form_submit_button("Assign worker", type="primary"):
            try:
                db.assign(job["id"], wid)
                flash(f'{workers[wid]["name"]} assigned to {job["id"]}')
                st.rerun()
            except DataError as e:
                st.error(str(e))


def _record_result(db, job, workers):
    w = workers.get(job["worker_id"], {})
    with st.form(f"result_{job['id']}"):
        st.markdown("**Record the result**")
        work_done = st.text_input("What did the worker do?",
                                  placeholder="e.g. Opened the wall panel and replaced the corroded pipe joint",
                                  help="Write what was actually done. FixIt uses this to learn which fixes work.")
        c1, c2, c3 = st.columns(3)
        cost = c1.number_input("Total cost (₹)", min_value=0, step=50, value=int(w.get("visit_cost", 0)))
        finished = c2.date_input("Date finished", value=today(), max_value=today(), format="DD/MM/YYYY")
        outcome = c3.radio("Did it fix the problem?", ["fixed", "came_back"], horizontal=False,
                           format_func=lambda o: "✅ Yes, fixed" if o == "fixed" else "❌ No, it came back")
        st.caption("Not sure yet? Wait a few days before recording. If the problem comes back later, "
                   "report it again and choose ❌ for this job.")
        if st.form_submit_button("Save result", type="primary"):
            _save(db, job, work_done, cost, finished, outcome)


def _save(db, job, work_done, cost, finished, outcome):
    if len((work_done or "").strip()) < 4:
        st.error("Please describe what the worker did, e.g. 'Replaced the tap washer'.")
        return
    if finished.isoformat() < job["date"]:
        st.error("The finish date can't be before the date the problem was reported.")
        return
    fresh = db.complaint(job["id"])
    if fresh is None or fresh["status"] == "done":   # protects against double clicks / two open tabs
        st.info("This job was already completed.")
        st.rerun()
        return
    try:
        agent = make_agent(db)
        record = agent.record_result({"flat": job["flat"], "category": job["category"],
                                      "description": job["description"], "date": finished.isoformat()},
                                     job["worker_id"], work_done, outcome, cost, learn=True, complaint_id=job["id"])
        db.complete(job["id"], record["id"])
    except (ValueError, DataError) as e:
        st.error(str(e))
        return
    except Exception:
        log.exception("saving result failed for %s", job["id"])
        st.error("Something went wrong while saving. Nothing was lost; please try again.")
        return
    if record["_remembered"]:
        flash("Saved. FixIt will remember this repair.", icon="🧠")
    else:
        flash("Saved. FixIt couldn't reach its memory, so it will learn this once you reload memory in Settings.",
                 icon="⚠️")
    st.rerun()
