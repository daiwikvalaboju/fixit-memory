"""➕ Report a problem: 1) save the complaint  2) read FixIt's advice  3) assign a worker."""

import uuid

import streamlit as st

from .. import ui
from ..config import log
from ..db import CATEGORY_LABEL, PRIORITIES, TRADE_FOR, DataError
from .common import flash, ai_ready, flat_label, get_db, link, make_agent, memory_online, today

STEPS = ["Describe the problem", "Read FixIt's advice", "Assign a worker"]


def render():
    db = get_db()
    flats = db.flats()
    ui.page_header("Report a problem",
                   "Tell FixIt what's wrong. It saves the complaint, looks at past repairs in this flat and the "
                   "rest of the building, and suggests who to send and what they should check.")
    if not flats:
        ui.empty_state("🏢", "Add your flats first", "FixIt needs to know your building before you can report problems.")
        link("settings", "Go to Settings", "⚙️")
        return

    cid = st.session_state.get("report_cid")
    complaint = db.complaint(cid) if cid else None
    if complaint is None:
        ui.steps(STEPS, 0)
        _report_form(db, flats)
        return
    ui.steps(STEPS, 1 if complaint["status"] == "open" else 3)
    _advice_and_assign(db, complaint, flats)


# ---------------------------------------------------------------- step 1
def _report_form(db, flats):
    # One token per form: if the button is clicked twice, the database returns the same complaint.
    token = st.session_state.setdefault("report_token", uuid.uuid4().hex)
    with st.form("report_form"):
        a, b = st.columns(2)
        flat = a.selectbox("Which flat?", list(flats), index=None, placeholder="Choose a flat",
                           format_func=lambda n: flat_label(flats, n))
        category = b.selectbox("What kind of problem?", list(CATEGORY_LABEL), index=None,
                               placeholder="Choose a type", format_func=CATEGORY_LABEL.get)
        description = st.text_area("What is wrong?", max_chars=500,
                                   placeholder="In the tenant's words, e.g. \"Water is leaking under the bathroom "
                                               "sink and the floor stays wet\"",
                                   help="A short, clear description helps FixIt find similar past repairs.")
        c, d = st.columns(2)
        priority = c.radio("How urgent is it?", PRIORITIES, index=1, horizontal=True,
                           help="Urgent = safety risk, or no water / no power.")
        day = d.date_input("Date reported", value=today(), max_value=today(), format="DD/MM/YYYY")
        submitted = st.form_submit_button("Save complaint and get advice", type="primary")
        st.caption("The complaint is saved first, so nothing is lost even if the AI is slow.")

    if not submitted:
        return
    if flat is None or category is None:
        st.error("Please choose the flat and the kind of problem.")
        return
    try:
        cid, created = db.add_complaint(flat, category, description, priority, day.isoformat(), token)
    except DataError as e:
        st.error(str(e))
        return
    st.session_state.report_cid = cid
    st.session_state.pop("report_token", None)
    if created:
        _get_advice(db, cid)
    st.rerun()


def _get_advice(db, cid):
    """Asks FixIt for advice and stores it with the complaint (so it survives a page refresh)."""
    c = db.complaint(cid)
    try:
        with st.spinner("Looking at past repairs and preparing advice..."):
            answer = make_agent(db).suggest(
                {k: c[k] for k in ("flat", "category", "description", "date")}, use_memory=True)
    except ValueError as e:              # e.g. no active plumber
        db.save_advice(cid, {"error": str(e)})
        return
    except Exception:                    # anything unexpected: log it, keep the complaint
        log.exception("advice failed for %s", cid)
        db.save_advice(cid, {"error": "FixIt couldn't prepare advice this time. You can still assign a worker below."})
        return
    s = answer.suggestion
    db.save_advice(cid, {"worker_id": s.worker_id, "what_to_check": s.what_to_check,
                         "replace": s.replace_instead_of_repair, "reason": s.reason,
                         "memories": [m["text"] for m in answer.memories],
                         "note": answer.note, "fallback": answer.fallback})


# ---------------------------------------------------------------- steps 2 and 3
def _advice_and_assign(db, complaint, flats):
    workers = db.workers()
    cid = complaint["id"]
    ui.card(f'<div class="title">Complaint {ui.esc(cid)} · {ui.esc(flat_label(flats, complaint["flat"]))}</div>'
            f'<div class="meta">{ui.esc(CATEGORY_LABEL.get(complaint["category"], complaint["category"]))} · '
            f'reported {ui.esc(ui.nice_date(complaint["date"]))}</div>'
            f'<div style="margin-top:8px">"{ui.esc(complaint["description"])}"</div>'
            f'<div style="margin-top:8px">{ui.pill(complaint["priority"], ui.PRIORITY_TONE[complaint["priority"]])}'
            f'{ui.pill("Saved", "green")}</div>', "muted")

    advice = complaint["advice"]
    left, right = st.columns([3, 2], gap="large")
    with left:
        if not advice:
            st.info("FixIt hasn't given advice for this complaint yet.")
            if st.button("Get FixIt's advice"):
                _get_advice(db, cid)
                st.rerun()
        elif "error" in advice:
            st.warning(advice["error"])
            if "Settings" in advice["error"]:
                link("settings", "Add a worker in Settings", "⚙️")
        else:
            if advice.get("note"):
                st.info(advice["note"])
            ui.advice_card(advice, workers)
            _compare(db, complaint, workers)
    with right:
        ui.section("Past repairs FixIt looked at", "Real repairs from your records.", "fact")
        mems = (advice or {}).get("memories") or []
        if not mems:
            st.caption("No similar past repairs were found, so the advice is based on the complaint only. "
                       "FixIt gets better as you record more repair results.")
        for text in mems[:8]:
            ui.memory_item(text)
        if len(mems) > 8:
            with st.expander(f"Show {len(mems) - 8} more"):
                for text in mems[8:]:
                    ui.memory_item(text)

    st.divider()
    if complaint["status"] == "open":
        _assign_form(db, complaint, workers, advice)
    else:
        who = workers.get(complaint["worker_id"], {}).get("name", "The worker")
        st.success(f"{who} is assigned to {cid}. When the work is done, record whether it was fixed on **Open jobs**.")
        link("jobs", "Go to Open jobs", "🛠️")
    if st.button("Report another problem", icon="➕"):
        st.session_state.pop("report_cid", None)
        st.session_state.pop(f"compare_{cid}", None)
        st.rerun()


def _assign_form(db, complaint, workers, advice):
    ui.section("Assign a worker", "Choose who will do the job. FixIt's suggestion is selected for you.")
    trade = TRADE_FOR[complaint["category"]]
    active = [w for w in workers.values() if w["active"]]
    # Workers with the right trade first, then everyone else (in case you want someone different).
    options = sorted(active, key=lambda w: (w["trade"] != trade, w["name"]))
    if not options:
        st.warning("You have no active workers. Add one in Settings.")
        link("settings", "Go to Settings", "⚙️")
        return
    suggested = (advice or {}).get("worker_id")
    ids = [w["id"] for w in options]
    with st.form(f"assign_{complaint['id']}"):
        wid = st.selectbox("Worker", ids, index=ids.index(suggested) if suggested in ids else 0,
                           format_func=lambda i: f'{workers[i]["name"]} ({workers[i]["trade"]}, ₹{workers[i]["visit_cost"]})'
                                                 + ("  ⭐ FixIt suggests" if i == suggested else ""))
        if st.form_submit_button("Assign worker", type="primary"):
            try:
                db.assign(complaint["id"], wid)
                flash(f"{workers[wid]['name']} assigned to {complaint['id']}")
                st.rerun()
            except DataError as e:
                st.error(str(e))


def _compare(db, complaint, workers):
    """Shows what FixIt would say WITHOUT past repairs, to see the difference memory makes."""
    key = f"compare_{complaint['id']}"
    if key not in st.session_state:
        if st.button("See the difference past repairs make", disabled=not (ai_ready() and memory_online()),
                     help="Asks FixIt again without looking at any past repairs, and shows both answers."):
            try:
                with st.spinner("Asking again without past repairs..."):
                    a = make_agent(db).suggest({k: complaint[k] for k in ("flat", "category", "description", "date")},
                                               use_memory=False)
                st.session_state[key] = {"worker_id": a.suggestion.worker_id, "what_to_check": a.suggestion.what_to_check,
                                         "replace": a.suggestion.replace_instead_of_repair, "reason": a.suggestion.reason,
                                         "fallback": a.fallback}
                st.rerun()
            except Exception:
                log.exception("compare failed")
                st.warning("Couldn't run the comparison right now. Please try again.")
        return
    st.caption("Without past repairs, FixIt would have said:")
    ui.advice_card(st.session_state[key], workers, title="Without past repairs", compact=True)
