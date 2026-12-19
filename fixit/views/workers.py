"""👷 Workers: whose fixes actually last, worked out from recorded results."""

import pandas as pd
import streamlit as st

from .. import ui
from ..insights import worker_details
from .common import ask_memory, get_db, link, memory_online, period_repairs, period_text


def render():
    db = get_db()
    workers = db.workers()
    repairs = period_repairs(db)
    ui.page_header("Worker performance",
                   f"How often each worker's repairs lasted in the {period_text(db)}. Every number comes from the "
                   "results you recorded (Fixed / Came back), never typed in by hand.")
    if not workers:
        ui.empty_state("👷", "No workers yet", "Add your plumbers, electricians and other workers in Settings.")
        link("settings", "Go to Settings", "⚙️")
        return

    rows = worker_details(repairs, workers)
    chart = ui.worker_chart(rows)
    if chart is not None:
        ui.section("Fixes that lasted, by worker", "Green = 70% or more of their repairs lasted. "
                   "Only workers with 3+ jobs are shown.", "fact")
        st.altair_chart(chart, width="stretch")

    ui.section("Every worker", "Repeat rate = how often the problem came back after their repair.", "fact")
    cols = st.columns(3)
    for i, r in enumerate(rows):
        w = workers[r["id"]]
        if r["jobs"] == 0:
            score, tone = "No jobs yet", ""
        elif not r["enough_data"]:
            score, tone = f"{r['success']}% · too few jobs to judge", ""
        else:
            score, tone = f"{r['success']}% lasted", "good" if r["success"] >= 70 else "bad"
        chips = "".join(ui.pill(f"{c.title()} {v['success']}% ({v['jobs']})",
                                "green" if v["success"] >= 70 else "red")
                        for c, v in r["by_category"].items())
        status = "" if r["active"] else ui.pill("Inactive", "grey")
        color = {"good": ui.GREEN, "bad": ui.RED}.get(tone, ui.MUTED)
        with cols[i % 3]:
            ui.card(f'{worker_block_html(w, status)}'
                    f'<div style="margin-top:12px; font-size:1.35rem; font-weight:700; color:{color}">{ui.esc(score)}</div>'
                    f'<div class="meta">{r["jobs"]} jobs · {r["came_back"]} came back'
                    f'{" · avg ₹" + format(r["avg_cost"], ",") if r["avg_cost"] else ""}</div>'
                    f'<div style="margin-top:8px">{chips}</div>')

    with st.expander("See all numbers as a table"):
        df = pd.DataFrame(rows)[["name", "trade", "jobs", "lasted", "came_back", "success", "repeat_rate", "avg_cost"]]
        st.dataframe(df, hide_index=True, width="stretch", column_config={
            "name": "Worker", "trade": "Trade", "jobs": "Jobs", "lasted": "Lasted", "came_back": "Came back",
            "success": st.column_config.NumberColumn("Lasted %", format="%d%%"),
            "repeat_rate": st.column_config.NumberColumn("Repeat rate", format="%d%%"),
            "avg_cost": st.column_config.NumberColumn("Avg cost", format="₹%d")})

    ui.section("FixIt's advice on your team", "Based on the recorded results above.", "ai")
    if st.button("🤖 Who is best at which job?", disabled=not memory_online()):
        with st.spinner("Thinking over your repair records..."):
            answer, error = ask_memory(
                "For each worker, which kinds of problems do their fixes last for, and where do their fixes keep "
                "coming back? Give one practical recommendation per worker, in short bullet points.")
        st.warning(error) if error else st.markdown(answer)


def worker_block_html(worker, extra=""):
    return ui.worker_block(worker, extra=f" {extra}" if extra else "")
