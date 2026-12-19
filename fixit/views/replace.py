"""⚖️ Repair or replace: when something keeps breaking, compare repairing again with replacing it."""

import streamlit as st

from .. import ui
from ..db import CATEGORY_LABEL
from ..insights import repair_vs_replace, replace_candidates
from .common import ask_memory, flat_label, get_db, link, memory_online


def render():
    db = get_db()
    s = db.settings()
    flats, workers = db.flats(), db.workers()
    repairs = db.repairs()
    ui.page_header("Repair or replace?",
                   "When something keeps breaking, FixIt compares the cost of repairing it again with the cost "
                   "of replacing it, using your real repair costs. Every assumption is shown.")
    if not repairs:
        ui.empty_state("⚖️", "No repairs recorded yet", "This page needs repair history to compare costs.")
        link("report", "Report a problem", "➕")
        return

    cands = replace_candidates(repairs)
    left, right = st.columns([2, 3], gap="large")
    with left:
        ui.section("Things that keep breaking", "Repaired 2+ times, and at least once the fix didn't last.", "fact")
        if not cands:
            st.caption("Nothing has failed repeatedly. You can still check any flat below.")
        options = [(c["flat"], c["category"]) for c in cands[:10]]
        labels = {o: f"Flat {o[0]} · {o[1].title()} · {c['came_back']} of {c['repairs']} came back"
                  for o, c in zip(options, cands)}
        mode = st.radio("Choose what to check", ["From the list", "Any flat"], horizontal=True,
                        index=0 if options else 1)
        if mode == "From the list" and options:
            flat, category = st.radio("Item", options, format_func=labels.get, label_visibility="collapsed")
        else:
            flat = st.selectbox("Flat", list(flats), format_func=lambda n: flat_label(flats, n))
            category = st.selectbox("Problem type", list(CATEGORY_LABEL), format_func=CATEGORY_LABEL.get)
        st.write("")
        item = s["replace_item"][category]
        cost = st.number_input(f"Cost to replace ({item}), in ₹", min_value=0, step=500,
                               value=int(s["replace_cost"][category]),
                               help="Your own estimate. You can change the default in Settings → Preferences.")

    with right:
        r = repair_vs_replace(repairs, flat, category, cost)
        _verdict(r, item)
        _numbers(r, item)

    if r["count"]:
        ui.section(f"Every {category} repair in Flat {flat}", "", "fact")
        st.altair_chart(ui.flat_timeline(r["repairs"], workers), width="stretch")

    ui.section("Ask FixIt", "A second opinion written by the AI, based on your repair records.", "ai")
    if st.button("🤖 What would you do?", disabled=not memory_online()):
        with st.spinner("Thinking over your repair records..."):
            answer, error = ask_memory(
                f"Flat {flat} has had {r['count']} {category} repairs costing Rs {r['spent']} in total; "
                f"{r['came_back']} of them came back. Replacing would cost about Rs {cost}. Based on the repair "
                f"records, should the manager repair it again or replace it? Explain briefly in 3 bullet points.")
        st.warning(error) if error else st.markdown(answer)


def _verdict(r, item):
    if r["verdict"] == "not_enough":
        ui.html_block('<div class="fx-verdict none">Not enough history to compare yet. FixIt needs at least '
                      '3 repairs of this kind in the building.</div>')
    elif r["verdict"] == "replace":
        ui.html_block(f'<div class="fx-verdict replace">If it breaks again, FixIt recommends: {ui.esc(item)}. '
                      f'Repairing again is likely to cost more.{ui.tag("estimate")}</div>')
    else:
        ui.html_block(f'<div class="fx-verdict repair">If it breaks again: repairing is still the cheaper choice.'
                      f'{ui.tag("estimate")}</div>')


def _numbers(r, item):
    c = st.columns(3)
    ui.kpi(c[0], "Repairs so far", r["count"], f"{r['came_back']} came back", "bad" if r["came_back"] else "")
    ui.kpi(c[1], "Spent on repairs", f"₹{r['spent']:,}", "recorded")
    ui.kpi(c[2], "Cost to replace", f"₹{r['replace_cost']:,}", "your estimate")
    if r["verdict"] == "not_enough":
        return
    chance = round(100 * r["chance"])
    ui.card(f'<div class="title">How FixIt worked this out{ui.tag("estimate")}</div>'
            f'<ol style="margin:8px 0 0 0; color:#334155">'
            f'<li>A repair of this kind lasted <b>{chance}%</b> of the time (based on {ui.esc(r["basis"])}).</li>'
            f'<li>An average repair costs <b>₹{r["avg_cost"]:,}</b>.</li>'
            f'<li>So repairing until it finally lasts is expected to cost about '
            f'<b>₹{r["avg_cost"]:,} ÷ {chance}% ≈ ₹{r["expected_repair_cost"]:,}</b>.</li>'
            f'<li>Replacing costs about <b>₹{r["replace_cost"]:,}</b>'
            f'{" and it has already failed 3+ times" if r["came_back"] >= 3 else ""}.</li></ol>'
            f'<div class="meta" style="margin-top:8px">Assumption: future repairs will last as often as past ones did. '
            f'This is an estimate, not a guarantee.</div>', "muted")
