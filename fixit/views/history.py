"""📚 Repair history: every repair, searchable, plus the building map and each flat's story."""

from datetime import date

import pandas as pd
import streamlit as st

from .. import ui
from ..db import CATEGORY_LABEL
from ..insights import flat_stats
from .common import flat_label, get_db, link


def render():
    db = get_db()
    flats, workers = db.flats(), db.workers()
    repairs = db.repairs()
    ui.page_header("Repair history",
                   "Every repair ever recorded: what the problem was, who fixed it, what they did, "
                   "and whether the fix lasted.")
    if not repairs:
        ui.empty_state("📚", "No repairs recorded yet",
                       "Repairs appear here after you record a result on the Open jobs page.")
        link("report", "Report a problem", "➕")
        return
    tab_list, tab_map, tab_flat = st.tabs(["📋 All repairs", "🏢 Building map", "📜 One flat's story"])
    with tab_list:
        _list(repairs, flats, workers)
    with tab_map:
        _map(repairs, flats)
    with tab_flat:
        _flat_story(repairs, flats, workers)


def _list(repairs, flats, workers):
    df = pd.DataFrame(repairs)
    df["worker"] = df["worker_id"].map(lambda w: workers.get(w, {}).get("name", w))
    df["result"] = df["outcome"].map({"fixed": "✅ Fix lasted", "came_back": "❌ Came back"})
    df["date"] = pd.to_datetime(df["date"]).dt.date

    f1, f2, f3, f4 = st.columns([3, 2, 2, 2])
    search = f1.text_input("Search", placeholder="Flat, worker, words like 'leak' or 'geyser'...")
    cats = f2.multiselect("Problem type", sorted(df["category"].unique()), format_func=str.title)
    names = f3.multiselect("Worker", sorted(df["worker"].unique()))
    result = f4.selectbox("Result", ["All results", "✅ Fix lasted", "❌ Came back"])
    d1, d2 = st.columns(2)
    start = d1.date_input("From", value=df["date"].min(), format="DD/MM/YYYY")
    end = d2.date_input("To", value=max(df["date"].max(), date.today()), format="DD/MM/YYYY")

    view = df[(df["date"] >= start) & (df["date"] <= end)]
    if cats:
        view = view[view["category"].isin(cats)]
    if names:
        view = view[view["worker"].isin(names)]
    if result != "All results":
        view = view[view["result"] == result]
    if search.strip():
        q = search.strip().lower()
        text = (view["flat"] + " " + view["worker"] + " " + view["description"] + " " + view["work_done"] + " "
                + view["category"]).str.lower()
        view = view[text.str.contains(q, regex=False)]
    view = view.sort_values("date", ascending=False)

    st.caption(f"Showing {len(view)} of {len(df)} repairs · click a row to see details.")
    if view.empty:
        ui.empty_state("🔎", "No repairs match", "Try removing a filter or searching for a different word.")
        return
    table = view[["date", "id", "flat", "category", "description", "worker", "work_done", "cost", "result"]]
    event = st.dataframe(
        table, hide_index=True, width="stretch", height=380, on_select="rerun", selection_mode="single-row",
        column_config={
            "date": st.column_config.DateColumn("Date", format="DD MMM YYYY"),
            "id": "Repair", "flat": "Flat", "category": st.column_config.TextColumn("Problem type"),
            "description": st.column_config.TextColumn("What was reported", width="large"),
            "worker": "Worker", "work_done": st.column_config.TextColumn("What was done", width="large"),
            "cost": st.column_config.NumberColumn("Cost", format="₹%d"), "result": "Result",
        })
    st.download_button("Download these repairs (CSV)", table.to_csv(index=False).encode(), "fixit-repairs.csv",
                       "text/csv")
    rows = event.selection.rows if event and event.selection else []
    if rows:
        r = table.iloc[rows[0]]
        same = df[(df["flat"] == r["flat"]) & (df["category"] == r["category"])]
        ui.card(f'<div class="title">Repair {ui.esc(r["id"])} · {ui.esc(flat_label(flats, r["flat"]))}</div>'
                f'<div class="meta">{r["date"]:%d %b %Y} · {ui.esc(CATEGORY_LABEL.get(r["category"], r["category"]))}</div>'
                f'<div class="fx-label">What was reported</div><div>{ui.esc(r["description"])}</div>'
                f'<div class="fx-label">What {ui.esc(r["worker"])} did</div><div>{ui.esc(r["work_done"])}</div>'
                f'<div class="fx-label">Cost and result</div><div>₹{int(r["cost"]):,} · {ui.esc(r["result"])}</div>'
                f'<div class="fx-label">History of this problem in this flat</div>'
                f'<div>{len(same)} {r["category"]} repair(s) in total, '
                f'{int((same["outcome"] == "came_back").sum())} came back.</div>', "accent")


def _map(repairs, flats):
    ui.section("The whole building at a glance",
               "Each square is a flat. Darker = more trouble. A dark column means a whole water line has a problem. "
               "Hover over a flat for details.", "fact")
    metric = st.radio("Colour by", list(ui.METRICS), horizontal=True)
    st.altair_chart(ui.building_map(flat_stats(repairs, flats), metric), width="stretch")


def _flat_story(repairs, flats, workers):
    stats = flat_stats(repairs, flats)
    worst = max(stats, key=lambda r: (r["came_back"], r["repairs"]))["flat"]
    numbers = list(flats)
    chosen = st.selectbox("Choose a flat", numbers, index=numbers.index(worst),
                          format_func=lambda n: flat_label(flats, n),
                          help="Starts with the flat whose repairs came back most often.")
    mine = sorted((r for r in repairs if r["flat"] == chosen), key=lambda r: r["date"])
    if not mine:
        ui.empty_state("🏠", f"No repairs for Flat {chosen}", "This flat hasn't needed any repairs yet.")
        return
    f = flats[chosen]
    c = st.columns(4)
    ui.kpi(c[0], "Repairs", len(mine))
    failed = sum(r["outcome"] == "came_back" for r in mine)
    ui.kpi(c[1], "Came back", failed, tone="bad" if failed else "good")
    ui.kpi(c[2], "Money spent", f"₹{sum(r['cost'] for r in mine):,}")
    ui.kpi(c[3], "Location", f"Floor {f['floor']}", f"Water line {f['water_line']}")
    ui.section("Timeline", "Each dot is one repair. Red = the problem came back. Green = the fix lasted.", "fact")
    st.altair_chart(ui.flat_timeline(mine, workers), width="stretch")
    for r in reversed(mine):
        ui.memory_item(f'{r["date"]} · {r["category"]} · {workers.get(r["worker_id"], {}).get("name", "?")}: '
                       f'{r["work_done"]} (₹{r["cost"]:,}) — '
                       + ("FIXED, the problem did not come back." if r["outcome"] == "fixed"
                          else "NOT FIXED, the problem came back."))
