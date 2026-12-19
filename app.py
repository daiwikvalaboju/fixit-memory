"""
FixIt Memory - the web app.

Start it by double-clicking "Start FixIt" (or: streamlit run app.py)

This file only builds the sidebar menu and runs the chosen page. Each page lives in fixit/views/.
"""

import streamlit as st

from fixit import ui
from fixit.config import ROOT
from fixit.views import (ai_insights, common, dashboard, history, jobs, replace, report, settings, welcome,
                         workers)

st.set_page_config(page_title="FixIt Memory", page_icon="🔧", layout="wide", initial_sidebar_state="auto")
ui.apply_css()
st.logo(str(ROOT / "assets" / "logo.svg"), size="large")

db = common.get_db()
empty = db.is_empty()
open_jobs = len(db.complaints(statuses=["open", "assigned"])) if not empty else 0

# url_path is fixed so links and bookmarks keep working.
pages = {
    "dashboard": st.Page(dashboard.render, title="Dashboard", icon="🏠", url_path="dashboard", default=not empty),
    "report": st.Page(report.render, title="Report a problem", icon="➕", url_path="report"),
    "jobs": st.Page(jobs.render, title=f"Open jobs ({open_jobs})" if open_jobs else "Open jobs", icon="🛠️",
                    url_path="jobs"),
    "history": st.Page(history.render, title="Repair history", icon="📚", url_path="history"),
    "insights": st.Page(ai_insights.render, title="Insights", icon="💡", url_path="insights"),
    "workers": st.Page(workers.render, title="Workers", icon="👷", url_path="workers"),
    "replace": st.Page(replace.render, title="Repair or replace", icon="⚖️", url_path="repair-or-replace"),
    "settings": st.Page(settings.render, title="Settings", icon="⚙️", url_path="settings"),
}
common.PAGES.clear()
common.PAGES.update(pages)

if empty:
    nav = st.navigation([st.Page(welcome.render, title="Welcome", icon="👋", url_path="welcome", default=True),
                         pages["settings"]])
else:
    nav = st.navigation({
        "": [pages["dashboard"]],
        "Daily work": [pages["report"], pages["jobs"]],
        "Records & insights": [pages["history"], pages["insights"], pages["workers"], pages["replace"]],
        "Setup": [pages["settings"]],
    })

with st.sidebar:
    s = db.settings()
    st.markdown(f"**{s['property_name']}**" + (f"  \n{s['property_city']}" if s["property_city"] else ""))
    ai, mem = common.ai_ready(), common.memory_online()
    st.caption(("🟢 AI assistant ready" if ai else "⚪ AI assistant off") + "  \n" +
               ("🟢 Repair memory connected" if mem else "⚪ Repair memory not connected"),
               help="See Settings → Connections for details.")

common.show_flash()
nav.run()
