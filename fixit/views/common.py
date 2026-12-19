"""
Things every page needs: the database, the AI assistant, the repair memory, and today's date.

WHY HERE: so each page file only contains what that page shows.
"""

from datetime import date

import streamlit as st

from ..agent import FixItAgent
from ..config import log
from ..db import Database
from ..insights import in_period
from ..llm import GroqLLM, LLMError, friendly_ai_error
from ..memory import BuildingMemory


@st.cache_resource
def _services():
    """Created once: the memory connection and the AI assistant (None if no key)."""
    memory = BuildingMemory()
    try:
        llm, error = GroqLLM(), None
    except LLMError as e:
        llm, error = None, str(e)
    return memory, llm, error


@st.cache_data(ttl=60, show_spinner=False)
def _memory_online() -> bool:
    """Checked at most once a minute, so pages stay fast."""
    return services()[0].is_online()


# Pages call these small wrappers. WHY: the cached functions above can then be swapped in tests.
def services():
    return _services()


def memory_online() -> bool:
    return _memory_online()


def refresh_status():
    """Forget the cached connection check (Settings → 'Check connections again')."""
    _memory_online.clear()


def get_db() -> Database:
    return Database()


def ai_ready() -> bool:
    return services()[1] is not None


def make_agent(db: Database) -> FixItAgent:
    memory, llm, _ = services()
    return FixItAgent(llm, memory if memory_online() else None, db.flats(), db.workers(), db.repair_log())


def ask_memory(question: str) -> tuple[str | None, str | None]:
    """Asks FixIt to think over everything it remembers. Returns (answer, error message)."""
    if not memory_online():
        return None, "FixIt can't reach its repair memory right now. See Settings → Connections."
    try:
        return services()[0].reflect(question), None
    except Exception as e:
        log.warning("reflect failed: %s", e)
        return None, friendly_ai_error(e)


def today() -> date:
    return date.today()


def period_repairs(db: Database) -> list[dict]:
    """Repairs inside the analysis period chosen in Settings."""
    return in_period(db.repairs(), today(), db.settings()["analysis_months"])


def flat_label(flats: dict, number: str) -> str:
    f = flats.get(number)
    if not f:
        return number
    tenant = f" · {f['tenant']}" if f.get("tenant") else ""
    return f"Flat {number}{tenant}"


def period_text(db: Database) -> str:
    return f"last {db.settings()['analysis_months']} months"


def flash(message: str, icon: str = "✅"):
    """A confirmation that survives the page reload after saving (shown by app.py as a pop-up)."""
    st.session_state.setdefault("_flash", []).append((message, icon))


def show_flash():
    for message, icon in st.session_state.pop("_flash", []):
        st.toast(message, icon=icon)


# app.py fills this with the sidebar pages, so any page can link to another one.
PAGES: dict = {}


def link(page_key: str, label: str, icon: str | None = None):
    if page_key in PAGES:
        st.page_link(PAGES[page_key], label=label, icon=icon)
