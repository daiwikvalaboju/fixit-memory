"""⚙️ Settings: your building, flats, workers, preferences, connections and data."""

import pandas as pd
import streamlit as st

from .. import ui
from ..config import settings as env
from ..db import CATEGORY_LABEL, TRADE_FOR, DataError
from ..seed import remember_all
from .common import ai_ready, flash, get_db, memory_online, refresh_status, services


def render():
    db = get_db()
    ui.page_header("Settings", "Your building, flats, workers and preferences. Changes are saved when you click Save.")
    tabs = st.tabs(["🏢 Property", "🚪 Flats", "👷 Workers", "🎚️ Preferences", "🔌 Connections", "🗂️ Data"])
    with tabs[0]:
        _property(db)
    with tabs[1]:
        _flats(db)
    with tabs[2]:
        _workers(db)
    with tabs[3]:
        _preferences(db)
    with tabs[4]:
        _connections(db)
    with tabs[5]:
        _data(db)


def _property(db):
    s = db.settings()
    with st.form("property"):
        name = st.text_input("Property name", value=s["property_name"], placeholder="e.g. Green Meadows Residency")
        city = st.text_input("Area and city", value=s["property_city"], placeholder="e.g. Gachibowli, Hyderabad")
        if st.form_submit_button("Save", type="primary"):
            if not name.strip():
                st.error("Please enter a property name.")
            else:
                db.save_settings({"property_name": name.strip(), "property_city": city.strip()})
                flash("Property details saved")
                st.rerun()


def _flats(db):
    flats = db.flats()
    ui.section("Your flats", "Flats stacked on top of each other usually share a water line (e.g. 102, 202, 302 "
               "are all on water line 2). FixIt uses this to spot problems that affect several flats.")
    if flats:
        df = pd.DataFrame(flats.values())[["flat", "floor", "water_line", "geyser_installed", "tenant"]]
        edited = st.data_editor(df, hide_index=True, width="stretch", disabled=["flat"], key="flats_editor",
                                column_config={
                                    "flat": "Flat", "floor": st.column_config.NumberColumn("Floor", min_value=0, step=1),
                                    "water_line": st.column_config.NumberColumn("Water line", min_value=1, step=1),
                                    "geyser_installed": st.column_config.NumberColumn("Geyser installed (year)",
                                                                                      min_value=1990, max_value=2100, step=1),
                                    "tenant": "Tenant"})
        if st.button("Save changes to flats", type="primary"):
            try:
                for row in edited.to_dict("records"):
                    geyser = None if pd.isna(row["geyser_installed"]) else int(row["geyser_installed"])
                    db.save_flat(row["flat"], int(row["floor"]), int(row["water_line"]), geyser, row["tenant"] or "")
                flash("Flats saved")
                st.rerun()
            except (DataError, ValueError, TypeError) as e:
                st.error(f"Couldn't save: {e}. Please check every row has a floor and a water line.")
    else:
        st.info("No flats yet. Add your first flat below.")
    with st.form("add_flat", clear_on_submit=True):
        st.markdown("**Add a flat**")
        a, b, c = st.columns(3)
        number = a.text_input("Flat number", placeholder="e.g. 302")
        floor = b.number_input("Floor", min_value=0, step=1, value=1)
        line = c.number_input("Water line", min_value=1, step=1, value=1,
                              help="Usually the last digits of the flat number (302 → line 2).")
        d, e = st.columns(2)
        tenant = d.text_input("Tenant name (optional)")
        geyser = e.number_input("Geyser installed (year, optional)", min_value=0, max_value=2100, step=1, value=0,
                                help="Leave 0 if there is no geyser or you don't know.")
        if st.form_submit_button("Add flat"):
            if number.strip() in flats:
                st.error(f"Flat {number.strip()} already exists. Edit it in the table above.")
            else:
                try:
                    db.save_flat(number, floor, line, int(geyser) or None, tenant)
                    flash(f"Flat {number.strip()} added")
                    st.rerun()
                except DataError as err:
                    st.error(str(err))


def _workers(db):
    workers = db.workers()
    ui.section("Your workers", "Untick 'Active' for someone who no longer works with you. Their past repairs stay "
               "in the records, but FixIt won't suggest them.")
    if workers:
        df = pd.DataFrame(workers.values())[["id", "name", "trade", "visit_cost", "phone", "active"]]
        df["active"] = df["active"].astype(bool)
        edited = st.data_editor(df, hide_index=True, width="stretch", disabled=["id", "trade"], key="workers_editor",
                                column_config={"id": "ID", "name": "Name", "trade": "Trade",
                                               "visit_cost": st.column_config.NumberColumn("Visit cost (₹)", min_value=0, step=50),
                                               "phone": "Phone", "active": "Active"})
        if st.button("Save changes to workers", type="primary"):
            try:
                for row in edited.to_dict("records"):
                    db.update_worker(row["id"], row["name"], int(row["visit_cost"] or 0), row["phone"] or "", row["active"])
                flash("Workers saved")
                st.rerun()
            except (DataError, ValueError, TypeError) as e:
                st.error(f"Couldn't save: {e}")
    else:
        st.info("No workers yet. Add your first worker below.")
    with st.form("add_worker", clear_on_submit=True):
        st.markdown("**Add a worker**")
        a, b, c, d = st.columns([3, 2, 2, 2])
        name = a.text_input("Name", placeholder="e.g. Ravi Kumar")
        trade = b.selectbox("Trade", sorted(set(TRADE_FOR.values())), format_func=str.title)
        cost = c.number_input("Visit cost (₹)", min_value=0, step=50, value=500)
        phone = d.text_input("Phone (optional)")
        if st.form_submit_button("Add worker"):
            try:
                wid = db.add_worker(name, trade, cost, phone)
                flash(f"{name.strip()} added ({wid})")
                st.rerun()
            except DataError as err:
                st.error(str(err))


def _preferences(db):
    s = db.settings()
    with st.form("preferences"):
        ui.section("How far back FixIt looks", "Used by the Dashboard, Insights and Workers pages.")
        months = st.slider("Analysis period (months)", 1, 24, int(s["analysis_months"]))
        ui.section("When is something a pattern?")
        a, b, c = st.columns(3)
        repeat = a.number_input("Same flat, same problem: repeat after this many repairs", 2, 10, int(s["repeat_min_visits"]))
        cluster_flats = b.number_input("Shared cause: at least this many flats", 2, 10, int(s["cluster_min_flats"]))
        cluster_days = c.number_input("Shared cause: within this many days", 7, 120, int(s["cluster_days"]))
        ui.section("Replacement costs", "Your own estimates, used on the Repair or Replace page.", "estimate")
        costs, items = {}, {}
        for cat in CATEGORY_LABEL:
            x, y = st.columns([3, 2])
            items[cat] = x.text_input(f"{cat.title()}: what would be replaced", value=s["replace_item"][cat])
            costs[cat] = int(y.number_input(f"{cat.title()}: cost (₹)", min_value=0, step=500, value=int(s["replace_cost"][cat])))
        if st.form_submit_button("Save preferences", type="primary"):
            db.save_settings({"analysis_months": months, "repeat_min_visits": int(repeat),
                              "cluster_min_flats": int(cluster_flats), "cluster_days": int(cluster_days),
                              "replace_cost": costs, "replace_item": {k: v.strip() or s["replace_item"][k] for k, v in items.items()}})
            flash("Preferences saved")
            st.rerun()


def _connections(db):
    memory, llm, llm_error = services()
    online = memory_online()
    ui.section("AI assistant", "Writes the advice for each complaint.")
    if ai_ready():
        st.success("Connected and ready.")
    else:
        st.error("Not connected. AI advice is switched off, but you can still report problems and assign workers. "
                 "Ask your developer to add GROQ_API_KEY to the .env file and restart FixIt.")
    ui.section("Repair memory", "Remembers every repair so FixIt can learn which fixes last.")
    if online:
        st.success("Connected. New repair results are remembered automatically.")
    else:
        st.error("Not connected. FixIt still saves everything, but can't learn from past repairs until memory is "
                 "connected. Check the internet connection and the HINDSIGHT settings in the .env file.")
    c1, c2 = st.columns(2)
    if c1.button("Check connections again"):
        refresh_status()
        st.rerun()
    repairs = db.repairs()
    if c2.button(f"Copy all {len(repairs)} repairs into memory", disabled=not online or not repairs,
                 help="Use this after loading the demo data, or if memory was offline when results were saved. "
                      "Safe to repeat. It can take a few minutes."):
        with st.spinner("Copying repairs into memory... this can take a few minutes."):
            try:
                n = remember_all(memory, repairs, db.flats(), db.workers())
                st.success(f"{n} repairs are now in FixIt's memory.")
            except Exception as e:
                st.error("Couldn't copy the repairs. Please try again in a few minutes.")
                st.caption(f"Technical detail for your developer: {e.__class__.__name__}")
    with st.expander("Technical details (for developers)"):
        st.write(f"Memory service: Hindsight at `{env.hindsight_url}` · memory bank `{env.bank_id}`")
        st.write(f"AI model: Groq `{env.groq_model}`")
        if llm_error:
            st.write(f"AI: {llm_error}")
        if memory.last_error:
            st.write(f"Memory last error: {memory.last_error}")
        st.caption("Keys are never shown here. Full error details are in data/runtime/fixit.log.")


def _data(db):
    ui.section("Demo data", "The demo building (Green Meadows Residency) with 50 flats, 6 workers and 4 months of "
               "sample repairs, so you can try every feature.")
    sure_demo = st.checkbox("I understand this replaces ALL current flats, workers, complaints and repairs.")
    if st.button("Load the demo building", disabled=not sure_demo):
        db.load_demo()
        db.save_settings({"analysis_months": 12})
        st.session_state.clear()
        flash("Demo building loaded. To let FixIt learn from it, use Connections → Copy all repairs into memory.")
        st.rerun()
    ui.section("Start fresh", "Removes all flats, workers, complaints and repairs from FixIt. Repairs already "
               "copied into FixIt's memory are not removed.")
    sure_clear = st.checkbox("I understand everything will be deleted and this can't be undone.")
    if st.button("Delete all data", disabled=not sure_clear):
        db.clear_all()
        st.session_state.clear()
        flash("All data deleted. Add your flats and workers to get started.", "🗑️")
        st.rerun()
    ui.section("Download your records")
    repairs = db.repairs()
    if repairs:
        st.download_button("Download all repairs (CSV)", pd.DataFrame(repairs).to_csv(index=False).encode(),
                           "fixit-all-repairs.csv", "text/csv")
    complaints = db.complaints()
    if complaints:
        df = pd.DataFrame(complaints).drop(columns=["advice", "request_token"])
        st.download_button("Download all complaints (CSV)", df.to_csv(index=False).encode(), "fixit-complaints.csv",
                           "text/csv")
    if not repairs and not complaints:
        st.caption("Nothing to download yet.")
