"""
FixIt Memory - the web page (Streamlit).

Run:  streamlit run app.py

Tabs:
  1. New complaint        -> agent suggests a worker, shows "What I remembered", you record the result
  2. Patterns & warnings  -> repeat problems and shared causes; ask the agent to explain
  3. Worker report card   -> who fixes things for good
  4. Proof                -> memory OFF vs ON results from scripts/compare.py
"""

import json
from datetime import date

import pandas as pd
import streamlit as st

from fixit.agent import TRADE_FOR, FixItAgent
from fixit.config import ROOT
from fixit.insights import repeat_alerts, report_card, shared_cause_alerts
from fixit.llm import GroqLLM, LLMError
from fixit.memory import BuildingMemory
from fixit.seed import load_history
from fixit.store import RepairLog, load_building, load_json, load_workers

st.set_page_config(page_title="FixIt Memory", page_icon="🔧", layout="wide")


# ---------------------------------------------------------------- shared objects
# @st.cache_resource: create these once, not on every click (Streamlit reruns the whole file).
@st.cache_resource
def resources():
    building, flats = load_building()
    workers = load_workers()
    memory = BuildingMemory()
    try:
        llm, llm_error = GroqLLM(), None
    except LLMError as e:
        llm, llm_error = None, str(e)
    return building, flats, workers, memory, llm, llm_error


building, flats, workers, memory, llm, llm_error = resources()
log = RepairLog()
memory_online = memory.is_online()
agent = FixItAgent(llm, memory if memory_online else None, flats, workers, log)

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("🔧 FixIt Memory")
    st.caption(f"{building['name']} · {building['city']} · {len(flats)} flats")
    use_memory = st.toggle("🧠 Memory ON", value=True,
                           help="Turn OFF to see how the agent answers without any history.")
    today = st.date_input("Today's date", value=date(2026, 10, 20),
                          help="The demo data runs Jun-Nov 2026.")
    st.divider()
    st.write("**Status**")
    st.write(("🟢" if memory_online else "🔴") + " Hindsight memory")
    st.write(("🟢" if llm else "🔴") + " Groq LLM")
    if llm_error:
        st.caption(llm_error)
    st.write(f"📒 {len(log.all())} repairs in the log")
    if st.button("Load 4 months of history", disabled=not memory_online,
                 help="Resets the log and loads Jun-Sep repairs into memory."):
        with st.spinner("Saving past repairs into Hindsight... (takes a few minutes)"):
            n = load_history(memory, log, flats, workers)
        st.success(f"Loaded {n} past repairs.")

tab1, tab2, tab3, tab4 = st.tabs(["📝 New complaint", "⚠️ Patterns & warnings",
                                  "👷 Worker report card", "📊 Proof"])

# ---------------------------------------------------------------- tab 1
with tab1:
    samples = load_json("new_complaints.json")
    pick = st.selectbox("Start from a sample complaint (optional)",
                        ["— type my own —"] + [f"{c['id']} · {c['date']} · Flat {c['flat']} · {c['description']}"
                                              for c in samples])
    sample = next((c for c in samples if pick.startswith(c["id"])), None)

    c1, c2 = st.columns(2)
    flat_list = sorted(flats)
    flat_no = c1.selectbox("Flat", flat_list,
                           index=flat_list.index(sample["flat"]) if sample else flat_list.index("302"))
    cats = list(TRADE_FOR)
    category = c2.selectbox("Problem type", cats, index=cats.index(sample["category"]) if sample else 0)
    description = st.text_area("What did the tenant say?",
                               value=sample["description"] if sample else "Water leaking under the bathroom sink")
    complaint_date = (date.fromisoformat(sample["date"]) if sample else today).isoformat()

    if st.button("Ask FixIt", type="primary", disabled=llm is None):
        if not description.strip():
            st.error("Please describe the problem.")
        else:
            complaint = {"flat": flat_no, "category": category,
                         "description": description.strip(), "date": complaint_date}
            with st.spinner("Remembering past repairs and thinking..."):
                st.session_state.answer = agent.suggest(complaint, use_memory=use_memory)
                st.session_state.complaint = complaint

    answer = st.session_state.get("answer")
    if answer:
        s = answer.suggestion
        w = workers[s.worker_id]
        left, right = st.columns([3, 2])
        with left:
            st.subheader(f"👉 Send {w['name']} ({w['trade']})")
            if s.replace_instead_of_repair:
                st.error("💡 Recommend REPLACING instead of repairing again.")
            st.write(f"**What to check:** {s.what_to_check}")
            st.info(f"**Why:** {s.reason}")
            if answer.note:
                st.warning(answer.note)
        with right:
            st.markdown(f"#### 🧠 What I remembered ({len(answer.memories)})")
            if not answer.memories:
                st.caption("Nothing. Memory is OFF or there is no history yet.")
            for m in answer.memories:
                st.caption(f"• {m['text']}")

        st.divider()
        st.markdown("#### After the repair: record the result (this is how FixIt learns)")
        with st.form("result"):
            ids = list(workers)
            who = st.selectbox("Who went?", ids, index=ids.index(s.worker_id),
                               format_func=lambda i: workers[i]["name"])
            work_done = st.text_input("What did they do?", value="")
            cost = st.number_input("Cost (Rs)", min_value=0, value=w["visit_cost"], step=50)
            outcome = st.radio("Result", ["fixed", "came_back"], horizontal=True,
                               format_func=lambda o: "✅ Fixed" if o == "fixed" else "❌ Came back")
            if st.form_submit_button("Save result"):
                try:
                    rec = agent.record_result(st.session_state.complaint, who, work_done, outcome, cost,
                                              learn=memory_online)
                    st.success(f"Saved {rec['id']}." + (" Remembered in Hindsight." if memory_online
                                                        else " (Memory offline: saved to log only.)"))
                    del st.session_state["answer"]
                except Exception as e:
                    st.error(f"Could not save: {e}")

# ---------------------------------------------------------------- tab 2
with tab2:
    records = log.all()
    st.subheader("🚨 Early warnings: same flat, same problem, again and again")
    alerts = repeat_alerts(records, today)
    if not alerts:
        st.caption("No repeat problems in the last 90 days.")
    for i, a in enumerate(alerts):
        st.warning(a["message"])
        if st.button("Ask the agent: repair or replace?", key=f"rep{i}", disabled=not memory_online):
            with st.spinner("Thinking over everything it remembers..."):
                st.write(memory.reflect(
                    f"Flat {a['flat']} has had {a['visits']} {a['category']} repairs recently. What was tried, "
                    f"which fixes failed, what is the likely real cause, and should we repair again or replace?"))

    st.subheader("🔗 Patterns across flats")
    patterns = shared_cause_alerts(records, flats, today)
    if not patterns:
        st.caption("No shared-cause patterns in the last 30 days.")
    for i, p in enumerate(patterns):
        st.error(p["message"])
        if st.button("Ask the agent: what's the shared cause?", key=f"pat{i}", disabled=not memory_online):
            with st.spinner("Thinking..."):
                st.write(memory.reflect(
                    f"Flats {', '.join(p['flats'])} on {p['group']} all had {p['category']} problems recently. "
                    f"Has this happened before? What fixed it last time, and who should we send?"))

# ---------------------------------------------------------------- tab 3
with tab3:
    card = report_card(log.all(), workers)
    if not card:
        st.caption("No repairs logged yet. Load the history from the sidebar.")
    else:
        df = pd.DataFrame(card)
        st.dataframe(df, hide_index=True, width="stretch")
        st.bar_chart(df.set_index("Worker")["Success %"])
        if st.button("Ask the agent: who is best at what?", disabled=not memory_online):
            with st.spinner("Thinking..."):
                st.write(memory.reflect(
                    "For each worker, which kinds of problems do their fixes last for, and where do their "
                    "fixes keep coming back? Give one practical recommendation per worker."))

# ---------------------------------------------------------------- tab 4
with tab4:
    path = ROOT / "eval" / "results.json"
    if not path.exists():
        st.info("Run `python scripts/compare.py` to measure memory OFF vs ON. The results appear here.")
    else:
        res = json.loads(path.read_text())
        off, on = res["memory_off"], res["memory_on"]
        st.subheader("Same complaints, same luck: memory OFF vs ON")
        m1, m2, m3 = st.columns(3)
        m1.metric("Repeat visits", on["repeat_visits"], on["repeat_visits"] - off["repeat_visits"],
                  delta_color="inverse")
        m2.metric("Still unresolved", on["still_unresolved"], on["still_unresolved"] - off["still_unresolved"],
                  delta_color="inverse")
        m3.metric("Total cost (Rs)", f"{on['total_cost']:,}", on["total_cost"] - off["total_cost"],
                  delta_color="inverse")
        st.caption(f"Repeat visits avoided by memory: {off['repeat_visits'] - on['repeat_visits']} "
                   f"(over {off['complaints']} new complaints, Oct-Nov 2026).")
        st.bar_chart(pd.DataFrame({"Memory OFF": [off["repeat_visits"], off["still_unresolved"]],
                                   "Memory ON": [on["repeat_visits"], on["still_unresolved"]]},
                                  index=["Repeat visits", "Still unresolved"]))
