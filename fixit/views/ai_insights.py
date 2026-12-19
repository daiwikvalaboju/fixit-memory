"""💡 Insights: what the repair history is telling you (recorded facts) + FixIt's advice (AI)."""

import json

import pandas as pd
import streamlit as st

from .. import ui
from ..config import ROOT
from ..insights import best_fixes, repeat_alerts, shared_cause_clusters
from .common import ask_memory, get_db, link, memory_online, period_repairs, period_text, today

EXAMPLES = ["Which flats keep having the same problem?", "Which plumber should I trust for wall leaks?",
            "What usually fixes low water pressure for good?", "Which appliances should we replace?"]


def render():
    db = get_db()
    s = db.settings()
    flats = db.flats()
    repairs = period_repairs(db)
    ui.page_header("Insights",
                   f"What your repair history from the {period_text(db)} is telling you. "
                   "📊 Recorded = counted from your records. 🤖 AI suggestion = FixIt's advice, based on those records.")
    if not repairs:
        ui.empty_state("💡", "Not enough history yet",
                       "Insights appear once repairs are recorded. Record results on the Open jobs page.")
        link("jobs", "Go to Open jobs", "🛠️")
        return
    if len(repairs) < 10:
        st.info(f"You have {len(repairs)} repairs recorded. Insights become more reliable after about 20.")

    can_ask = memory_online()
    t1, t2, t3, t4 = st.tabs(["🔁 Repeat problems", "🔗 Shared causes", "🛠️ What works", "💬 Ask FixIt"])

    with t1:
        ui.section("Problems that keep coming back",
                   f"The same flat needed the same kind of repair {s['repeat_min_visits']} or more times.", "fact")
        alerts = repeat_alerts(repairs, today(), days=s["analysis_months"] * 31, min_visits=s["repeat_min_visits"])
        if not alerts:
            ui.empty_state("✅", "No repeat problems", "No flat needed the same repair again and again.")
        for i, a in enumerate(alerts):
            ui.card(f'<div class="title">Flat {ui.esc(a["flat"])} · {ui.esc(a["category"]).title()}</div>'
                    f'<div class="meta">{a["visits"]} repairs · {a["failed"]} came back · ₹{a["spent"]:,} spent</div>')
            _ask_button(f"rep{i}", "🤖 What should I do?", can_ask,
                        f"Flat {a['flat']} needed {a['visits']} {a['category']} repairs and {a['failed']} of them came back. "
                        f"Based on the repair records: what was tried, which fixes failed, what is the likely real "
                        f"cause, and what should the manager do next? Answer in 4 short bullet points.")

    with t2:
        ui.section("Several flats, one cause?",
                   f"{s['cluster_min_flats']}+ flats on the same water line (plumbing) or floor (electrical) had the "
                   f"same kind of problem within {s['cluster_days']} days. That often means one shared cause.", "fact")
        clusters = shared_cause_clusters(repairs, flats, s["cluster_days"], s["cluster_min_flats"])
        if not clusters:
            ui.empty_state("✅", "No shared causes found", "Problems in different flats look unrelated.")
        for i, c in enumerate(clusters):
            lasted = "".join(f"<li>{ui.esc(w)}</li>" for w in c["fixes_that_lasted"][:3]) or "<li>None yet</li>"
            ui.card(f'<div class="title">{len(c["flats"])} flats on {ui.esc(c["group"])} · {ui.esc(c["category"])}</div>'
                    f'<div class="meta">Flats {ui.esc(", ".join(c["flats"]))} · {ui.nice_date(c["from"])} to {ui.nice_date(c["to"])} · '
                    f'{c["came_back"]} repair(s) came back</div>'
                    f'<div class="fx-label">Fixes that lasted in this group</div><ul style="margin:4px 0 0 0">{lasted}</ul>')
            _ask_button(f"pat{i}", "🤖 Is this one shared cause?", can_ask,
                        f"Flats {', '.join(c['flats'])} on {c['group']} all had {c['category']} problems between "
                        f"{c['from']} and {c['to']}. Based on the repair records, is this likely one shared cause? "
                        f"What fixed it before, and who should be sent? Answer in 4 short bullet points.")

    with t3:
        ui.section("Which fixes actually last?", "Grouped by what the worker did. Only fixes used 2+ times.", "fact")
        fixes = best_fixes(repairs)
        if not fixes:
            ui.empty_state("🛠️", "Not enough repeated fixes yet", "Each kind of fix needs to be used at least twice.")
        else:
            df = pd.DataFrame(fixes)
            df["category"] = df["category"].str.title()
            st.dataframe(df[["category", "work_done", "times_used", "lasted", "success"]], hide_index=True,
                         width="stretch", column_config={
                             "category": "Problem type", "work_done": st.column_config.TextColumn("What was done", width="large"),
                             "times_used": "Times used", "lasted": "Lasted",
                             "success": st.column_config.ProgressColumn("Fix lasted", format="%d%%", min_value=0, max_value=100)})

    with t4:
        _chat(can_ask)

    with st.expander("Does memory really help? (test results)"):
        _proof()


def _ask_button(key, label, can_ask, question):
    if st.button(label, key=key, disabled=not can_ask,
                 help=None if can_ask else "FixIt's memory isn't connected. See Settings → Connections."):
        with st.spinner("FixIt is thinking over your repair records..."):
            answer, error = ask_memory(question)
        if error:
            st.warning(error)
        else:
            ui.html_block(f'<div class="fx-label">FixIt says {ui.tag("ai")}</div>')
            st.markdown(answer)


def _chat(can_ask):
    ui.section("Ask FixIt anything", "Ask in plain words about any flat, worker or problem. FixIt answers from "
               "your repair records. Please double-check important decisions.", "ai")
    if not can_ask:
        st.warning("FixIt's memory isn't connected right now, so it can't answer questions. See Settings → Connections.")
        return
    history = st.session_state.setdefault("chat", [])
    cols = st.columns(len(EXAMPLES))
    clicked = next((q for col, q in zip(cols, EXAMPLES) if col.button(q, width="stretch")), None)
    for role, text in history:
        with st.chat_message(role, avatar="🧑‍💼" if role == "user" else "🔧"):
            st.markdown(text)
    typed = st.chat_input("Type your question, e.g. 'Why does flat 402 keep leaking?'")
    question = (typed or clicked or "").strip()
    if question:
        history.append(("user", question))
        with st.chat_message("user", avatar="🧑‍💼"):
            st.markdown(question)
        with st.chat_message("assistant", avatar="🔧"):
            with st.spinner("Thinking over your repair records..."):
                answer, error = ask_memory(question)
            reply = answer if answer else f"⚠️ {error}"
            st.markdown(reply)
        history.append(("assistant", reply))
    if history and st.button("Clear conversation"):
        st.session_state.chat = []
        st.rerun()


def _proof():
    path = ROOT / "eval" / "results.json"
    if not path.exists():
        st.write("A test that replays two months of complaints with memory OFF and with memory ON hasn't been run "
                 "yet. Your developer can run it with `python scripts/compare.py --limit 15`; "
                 "the results will then appear here.")
        return
    try:
        res = json.loads(path.read_text())
        off, on = res["memory_off"], res["memory_on"]
    except (ValueError, KeyError):
        st.warning("The saved test results couldn't be read. Run the test again.")
        return
    st.caption(f"The same {off['complaints']} complaints, with the same luck, handled twice.")
    c = st.columns(3)
    ui.kpi(c[0], "Repeat visits", f"{off['repeat_visits']} → {on['repeat_visits']}", "without → with memory")
    ui.kpi(c[1], "Still unresolved", f"{off['still_unresolved']} → {on['still_unresolved']}", "without → with memory")
    ui.kpi(c[2], "Total cost", f"₹{off['total_cost']:,} → ₹{on['total_cost']:,}", "without → with memory")
