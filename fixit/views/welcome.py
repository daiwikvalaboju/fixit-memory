"""👋 Welcome: shown when FixIt has no data yet. Try the demo, or set up your own building."""

import streamlit as st

from .. import ui
from .common import flash, get_db, link


def render():
    ui.page_header("Welcome to FixIt Memory",
                   "FixIt remembers every repair in your building, learns which fixes last, spots problems that keep "
                   "coming back, and tells you who to send next time.")
    st.markdown("#### How it works")
    c = st.columns(4)
    for col, (icon, title, text) in zip(c, [
        ("➕", "1. Report a problem", "Choose the flat and describe what's wrong."),
        ("🤖", "2. Get advice", "FixIt checks past repairs and suggests who to send and what to check."),
        ("🛠️", "3. Record the result", "Tell FixIt whether the repair fixed the problem."),
        ("💡", "4. FixIt learns", "Next time, it avoids fixes that didn't last."),
    ]):
        with col:
            ui.card(f'<div style="font-size:1.6rem">{icon}</div><div class="title">{title}</div>'
                    f'<div class="meta">{text}</div>')
    st.markdown("#### Get started")
    a, b = st.columns(2)
    with a:
        ui.card('<div class="title">🏢 Explore the demo building</div><div class="meta">Green Meadows Residency: '
                '50 flats, 6 workers and 4 months of sample repairs. The best way to see what FixIt can do.</div>')
        if st.button("Load the demo building", type="primary", width="stretch"):
            db = get_db()
            db.load_demo()
            db.save_settings({"analysis_months": 12})
            flash("Demo building loaded. Welcome to FixIt!")
            st.rerun()
    with b:
        ui.card('<div class="title">🔑 Set up my own building</div><div class="meta">Add your property name, flats '
                'and workers in Settings. Then report your first problem.</div>')
        link("settings", "Open Settings", "⚙️")
