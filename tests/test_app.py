"""
Tests for the web app pages, the database and the new calculations.
They use a temporary database and fake AI/memory, so no keys or internet are needed.

Run:  python -m pytest -q
"""

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_fixit import FakeHindsightClient, FakeLLM  # noqa: E402

from fixit import config  # noqa: E402
from fixit.db import Database, DataError  # noqa: E402
from fixit.insights import repair_vs_replace, shared_cause_clusters  # noqa: E402
from fixit.llm import friendly_ai_error  # noqa: E402
from fixit.memory import BuildingMemory  # noqa: E402
from fixit.views import common  # noqa: E402

VIEWS = ["dashboard", "report", "jobs", "history", "ai_insights", "workers", "replace", "settings", "welcome"]


class AlwaysFailLLM:
    def complete(self, messages):
        raise RuntimeError("Error code: 429 rate limit reached")


class _Online:
    """Stands in for the cached memory_online() function (callable + .clear())."""
    def __init__(self, value):
        self.value = value

    def __call__(self):
        return self.value

    def clear(self):
        pass


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A fresh database + fake services, wired into the pages. Returns a helper object."""
    path = tmp_path / "fixit.db"

    class Env:
        db = Database(path)
        client = FakeHindsightClient()
        memory = BuildingMemory("test", client)
        llm = None

        def set(self, ai=True, online=True, llm=None):
            self.llm = llm or (FakeLLM(self.db.workers()) if ai else None)
            monkeypatch.setattr(common, "_services", lambda: (self.memory, self.llm, None if self.llm else "no key"))
            monkeypatch.setattr(common, "_memory_online", _Online(online))

        def page(self, view):
            return AppTest.from_string(f"from fixit.views import {view}\n{view}.render()", default_timeout=30)

    e = Env()
    monkeypatch.setattr(config, "DB_PATH", path)      # every Database() now uses the temp file
    e.set()
    return e


def demo(env):
    env.db.load_demo()
    env.db.save_settings({"analysis_months": 12})
    from fixit.seed import remember_all
    remember_all(env.memory, env.db.repairs(), env.db.flats(), env.db.workers())
    env.set()


def by_label(elements, label):
    return next(e for e in elements if e.label == label)


# ---------------------------------------------------------------- every page renders
@pytest.mark.parametrize("with_demo", [True, False])
@pytest.mark.parametrize("ai,online", [(True, True), (False, False)])
def test_every_page_renders(env, with_demo, ai, online):
    if with_demo:
        demo(env)
    env.set(ai=ai, online=online)
    for view in VIEWS:
        at = env.page(view).run()
        assert not at.exception, f"{view}: {at.exception}"


def test_full_app_router(env):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not at.exception                                  # empty database -> welcome page
    assert any("Welcome to FixIt" in m.value for m in at.markdown)
    demo(env)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not at.exception
    assert any("Green Meadows Residency" in m.value for m in at.markdown)


def test_empty_database_shows_friendly_empty_states(env):
    at = env.page("history").run()
    assert any("No repairs recorded yet" in m.value for m in at.markdown)
    at = env.page("report").run()
    assert any("Add your flats first" in m.value for m in at.markdown)


# ---------------------------------------------------------------- report -> assign -> record
def test_report_flow_saves_complaint_advice_and_assignment(env):
    demo(env)
    at = env.page("report").run()
    by_label(at.selectbox, "Which flat?").set_value("302")
    by_label(at.selectbox, "What kind of problem?").set_value("plumbing")
    by_label(at.text_area, "What is wrong?").input("Water leaking under the bathroom sink")
    by_label(at.radio, "How urgent is it?").set_value("Urgent")
    by_label(at.button, "Save complaint and get advice").click().run()
    assert not at.exception
    [c] = env.db.complaints()
    assert c["id"] == "C-1001" and c["priority"] == "Urgent" and c["status"] == "open"
    assert c["advice"]["worker_id"] == "W1"                 # memory steers away from the failed plumber
    assert c["advice"]["memories"]                          # the past repairs it used are stored

    by_label(at.button, "Assign worker").click().run()
    assert env.db.complaint("C-1001")["status"] == "assigned"
    assert env.db.complaint("C-1001")["worker_id"] == "W1"


def test_report_validation_messages(env):
    demo(env)
    at = env.page("report").run()
    by_label(at.button, "Save complaint and get advice").click().run()
    assert any("choose the flat" in e.value for e in at.error)
    by_label(at.selectbox, "Which flat?").set_value("302")
    by_label(at.selectbox, "What kind of problem?").set_value("plumbing")
    by_label(at.text_area, "What is wrong?").input("bad")
    by_label(at.button, "Save complaint and get advice").click().run()
    assert any("describe the problem" in e.value for e in at.error)
    assert env.db.complaints() == []


def test_double_submit_creates_one_complaint(env):
    demo(env)
    a = env.db.add_complaint("302", "plumbing", "Leak under the sink", "Normal", "2026-12-01", "token-1")
    b = env.db.add_complaint("302", "plumbing", "Leak under the sink", "Normal", "2026-12-01", "token-1")
    assert a == ("C-1001", True) and b == ("C-1001", False)
    assert len(env.db.complaints()) == 1


def test_record_result_completes_job_and_teaches_memory(env):
    demo(env)
    cid, _ = env.db.add_complaint("402", "plumbing", "Damp wall in bedroom", "Normal", "2026-12-01", "t")
    env.db.assign(cid, "W1")
    before = len(env.client.items)
    at = env.page("jobs").run()
    by_label(at.text_input, "What did the worker do?").input("Replaced the corroded pipe joint")
    by_label(at.button, "Save result").click().run()
    assert not at.exception
    done = env.db.complaint(cid)
    assert done["status"] == "done" and done["repair_id"]
    repair = env.db.repairs()[-1]
    assert repair["complaint_id"] == cid and repair["outcome"] == "fixed"
    assert len(env.client.items) == before + 1               # remembered in memory
    assert env.db.complaints(statuses=["open", "assigned"]) == []
    with pytest.raises(DataError):
        env.db.assign(cid, "W2")                             # a finished job can't be reassigned


def test_record_result_requires_description(env):
    demo(env)
    cid, _ = env.db.add_complaint("402", "plumbing", "Damp wall in bedroom", "Normal", "2026-12-01", "t")
    env.db.assign(cid, "W1")
    at = env.page("jobs").run()
    by_label(at.button, "Save result").click().run()
    assert any("describe what the worker did" in e.value for e in at.error)
    assert env.db.complaint(cid)["status"] == "assigned"


# ---------------------------------------------------------------- failures are handled kindly
def test_ai_failure_falls_back_with_friendly_note(env):
    demo(env)
    env.set(llm=AlwaysFailLLM())
    at = env.page("report").run()
    by_label(at.selectbox, "Which flat?").set_value("205")
    by_label(at.selectbox, "What kind of problem?").set_value("appliance")
    by_label(at.text_area, "What is wrong?").input("Geyser not heating water")
    by_label(at.button, "Save complaint and get advice").click().run()
    assert not at.exception
    advice = env.db.complaints()[0]["advice"]
    assert advice["fallback"] is True and "busy" in advice["note"]
    assert env.db.workers()[advice["worker_id"]]["trade"] == "appliance technician"


def test_no_ai_key_still_works(env):
    demo(env)
    env.set(ai=False)
    cid, _ = env.db.add_complaint("101", "carpentry", "Main door lock is jammed", "Low", "2026-12-01", "t")
    from fixit.views.report import _get_advice
    _get_advice(env.db, cid)
    advice = env.db.complaint(cid)["advice"]
    assert advice["fallback"] and "switched off" in advice["note"] and advice["worker_id"] == "W6"


def test_no_active_worker_gives_clear_message(env):
    demo(env)
    env.db.update_worker("W6", "Prakash Rao", 500, "", active=False)
    cid, _ = env.db.add_complaint("101", "carpentry", "Main door lock is jammed", "Low", "2026-12-01", "t")
    from fixit.views.report import _get_advice
    _get_advice(env.db, cid)
    assert "Settings" in env.db.complaint(cid)["advice"]["error"]


def test_memory_reflect_error_is_friendly(env, monkeypatch):
    demo(env)

    def boom(*a, **k):
        raise TimeoutError("timed out")
    monkeypatch.setattr(env.memory, "reflect", boom)
    answer, error = common.ask_memory("anything")
    assert answer is None and "internet" in error
    env.set(online=False)
    answer, error = common.ask_memory("anything")
    assert "Settings" in error


def test_friendly_ai_error_messages():
    assert "busy" in friendly_ai_error("429 Too Many Requests")
    assert "key" in friendly_ai_error("401 invalid_api_key")
    assert "internet" in friendly_ai_error("Connection timed out")


# ---------------------------------------------------------------- settings
def test_settings_add_worker_and_flat(env):
    demo(env)
    at = env.page("settings").run()
    by_label(at.text_input, "Name").input("Anil Verma")
    by_label(at.button, "Add worker").click().run()
    assert any(w["name"] == "Anil Verma" for w in env.db.workers().values())
    at = env.page("settings").run()
    by_label(at.text_input, "Flat number").input("601")
    by_label(at.button, "Add flat").click().run()
    assert "601" in env.db.flats()
    with pytest.raises(DataError):
        env.db.add_worker("  ", "plumber", 100)


def test_settings_load_demo_requires_confirmation(env):
    at = env.page("settings").run()
    assert by_label(at.button, "Load the demo building").disabled
    by_label(at.checkbox, "I understand this replaces ALL current flats, workers, complaints and repairs.").check().run()
    by_label(at.button, "Load the demo building").click().run()
    assert len(env.db.flats()) == 50 and len(env.db.repairs()) == 128


# ---------------------------------------------------------------- calculations
def test_repair_vs_replace_uses_real_costs(env):
    demo(env)
    r = repair_vs_replace(env.db.repairs(), "205", "appliance", 9500)
    assert r["count"] == 4 and r["came_back"] == 4 and r["verdict"] == "replace"
    assert r["spent"] == sum(x["cost"] for x in r["repairs"])
    none = repair_vs_replace([], "205", "appliance", 9500)
    assert none["verdict"] == "not_enough"


def test_shared_cause_finds_water_line_7(env):
    demo(env)
    clusters = shared_cause_clusters(env.db.repairs(), env.db.flats(), 30, 3)
    line7 = next(c for c in clusters if c["group"] == "water line 7")
    assert len(line7["flats"]) >= 3
