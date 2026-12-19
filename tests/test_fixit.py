"""
Offline tests: no Hindsight server, no Groq key needed.
We replace Hindsight and the LLM with small FAKES that behave the same way.

Run:  python -m pytest -q
"""

import json
import re
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from fixit.agent import FixItAgent  # noqa: E402
from fixit.insights import repeat_alerts, report_card, shared_cause_alerts  # noqa: E402
from fixit.memory import BuildingMemory  # noqa: E402
from fixit.seed import load_history  # noqa: E402
from fixit.store import RepairLog, load_building, load_json, load_workers  # noqa: E402


# ---------------------------------------------------------------- fakes
class FakeHindsightClient:
    """Stores memories in a list. Recall = simple tag/keyword match (real Hindsight is much smarter)."""
    def __init__(self):
        self.items = []

    def get_version(self):
        return "fake"

    def create_bank(self, **kw):
        pass

    def retain(self, bank_id, content, tags=None, **kw):
        self.items.append({"id": str(len(self.items)), "text": content, "tags": tags or []})

    def retain_batch(self, bank_id, items, **kw):
        for it in items:
            self.retain(bank_id, it["content"], tags=it.get("tags"))

    def recall(self, bank_id, query, tags=None, **kw):
        if tags:
            hits = [i for i in self.items if set(tags) & set(i["tags"])]
        else:
            words = set(re.findall(r"[a-z]+", query.lower()))
            hits = [i for i in self.items if len(words & set(re.findall(r"[a-z]+", i["text"].lower()))) > 8]
        return SimpleNamespace(results=[SimpleNamespace(id=h["id"], text=h["text"], occurred_start=None,
                                                         mentioned_at=None) for h in hits[-6:]])

    def reflect(self, bank_id, query, **kw):
        return SimpleNamespace(text=f"reflection over {len(self.items)} memories")


class FakeLLM:
    """Behaves like a sensible model: avoids a worker whose fix in THIS flat came back."""
    def __init__(self, workers):
        self.workers = workers

    def complete(self, messages):
        prompt = messages[1]["content"]
        flat = re.search(r"Flat (\d+):", prompt).group(1)
        trade = {"plumbing": "plumber", "electrical": "electrician", "appliance": "appliance technician",
                 "carpentry": "carpenter"}[re.search(r"Category: (\w+)", prompt).group(1)]
        options = sorted((w for w in self.workers.values() if w["trade"] == trade), key=lambda w: w["visit_cost"])
        memory_lines = [m for m in prompt.split("\n") if m.startswith("[") and f"Flat {flat}" in m]
        failed = {w["id"] for w in options for m in memory_lines if w["name"] in m and "NOT FIXED" in m}
        choice = next((w for w in options if w["id"] not in failed), options[0])
        return json.dumps({"worker_id": choice["id"], "what_to_check": "check it",
                           "replace_instead_of_repair": False, "reason": "test"})


class ScriptedLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def complete(self, messages):
        self.calls += 1
        return self.replies.pop(0)


@pytest.fixture
def world(tmp_path):
    _, flats = load_building()
    workers = load_workers()
    log = RepairLog(tmp_path / "log.jsonl")
    memory = BuildingMemory(bank_id="test", client=FakeHindsightClient())
    return flats, workers, log, memory


LEAK_302 = {"flat": "302", "category": "plumbing", "date": "2026-10-10",
            "description": "Water leaking under the bathroom sink"}


# ---------------------------------------------------------------- tests
def test_data_is_consistent():
    _, flats = load_building()
    workers = load_workers()
    history = load_json("history.json")
    truth = load_json("truth.json")["causes"]
    assert len(flats) == 50 and len(history) > 50
    for r in history:
        assert r["flat"] in flats and r["worker_id"] in workers and r["id"] in truth
        assert r["outcome"] in ("fixed", "came_back")
        date.fromisoformat(r["date"])


def test_memory_changes_the_decision(world):
    """The core claim: the same complaint gets a different answer once memory is loaded."""
    flats, workers, log, memory = world
    agent = FixItAgent(FakeLLM(workers), memory, flats, workers, log)
    before = agent.suggest(LEAK_302, use_memory=True)
    assert before.memories == []                       # nothing remembered yet
    load_history(memory, log, flats, workers)
    after = agent.suggest(LEAK_302, use_memory=True)
    assert after.memories                              # it recalled Flat 302's history
    assert before.suggestion.worker_id == "W2"         # cheapest plumber without memory
    assert after.suggestion.worker_id == "W1"          # avoids the plumber whose fixes came back
    off = agent.suggest(LEAK_302, use_memory=False)
    assert off.memories == []


def test_retry_on_wrong_trade_then_success(world):
    flats, workers, log, _ = world
    llm = ScriptedLLM([
        '{"worker_id": "W3", "what_to_check": "x", "reason": "y"}',    # electrician for a leak -> rejected
        'Sure! ```json {"worker_id": "W1", "what_to_check": "pipe", "reason": "ok"} ```',
    ])
    answer = FixItAgent(llm, None, flats, workers, log).suggest(LEAK_302)
    assert answer.suggestion.worker_id == "W1" and not answer.fallback and llm.calls == 2


def test_backup_rule_when_llm_keeps_failing(world):
    flats, workers, log, _ = world
    log.reset(load_json("history.json"))
    answer = FixItAgent(ScriptedLLM(["not json"] * 3), None, flats, workers, log).suggest(LEAK_302)
    assert answer.fallback
    assert workers[answer.suggestion.worker_id]["trade"] == "plumber"


def test_memory_down_still_answers(world):
    flats, workers, log, _ = world

    class Broken(FakeHindsightClient):
        def recall(self, *a, **k):
            raise ConnectionError("down")

    agent = FixItAgent(FakeLLM(workers), BuildingMemory("x", Broken()), flats, workers, log)
    answer = agent.suggest(LEAK_302)
    assert "couldn't reach its memory" in answer.note and answer.memories == []


def test_bad_inputs_are_rejected(world):
    flats, workers, log, memory = world
    agent = FixItAgent(FakeLLM(workers), memory, flats, workers, log)
    with pytest.raises(ValueError):
        agent.suggest(dict(LEAK_302, flat="999"))
    with pytest.raises(ValueError):
        agent.record_result(LEAK_302, "W1", "x", "maybe", 100)


def test_record_result_learns(world):
    flats, workers, log, memory = world
    agent = FixItAgent(FakeLLM(workers), memory, flats, workers, log)
    rec = agent.record_result(LEAK_302, "W1", "Replaced pipe section", "fixed", 2200)
    assert log.all()[-1]["id"] == rec["id"]
    assert "Ravi Kumar" in memory.client.items[-1]["text"]
    assert "flat:302" in memory.client.items[-1]["tags"]


def test_insights():
    _, flats = load_building()
    workers = load_workers()
    history = load_json("history.json")
    card = {row["Worker"]: row for row in report_card(history, workers)}
    assert card["Ravi Kumar"]["Success %"] > card["Suresh Babu"]["Success %"]
    assert any(a["flat"] == "302" for a in repeat_alerts(history, date(2026, 7, 15)))
    patterns = shared_cause_alerts(history, flats, date(2026, 7, 25))
    assert any(p["group"] == "water line 7" for p in patterns)


def test_compare_simulation_runs(world, tmp_path):
    """End-to-end: the simulator runs both modes. (Numbers come from fakes, so we don't assert on them.)"""
    from compare import simulate
    flats, workers, _, memory = world
    truth = load_json("truth.json")
    complaints = load_json("new_complaints.json")[:8]
    for learn, mem in ((False, None), (True, memory)):
        run_log = RepairLog(tmp_path / f"{learn}.jsonl")
        run_log.reset(load_json("history.json"))
        if mem:
            load_history(mem, run_log, flats, workers)
        res = simulate(FixItAgent(FakeLLM(workers), mem, flats, workers, run_log),
                       complaints, truth, workers, learn=learn)
        assert res["total_visits"] >= len(complaints)
        assert res["repeat_visits"] == res["total_visits"] - len(complaints)


def test_building_numbers():
    from fixit.insights import flat_stats, money_wasted
    _, flats = load_building()
    history = load_json("history.json")
    rows = flat_stats(history, flats)
    assert len(rows) == 50
    assert sum(r["repairs"] for r in rows) == len(history)
    assert money_wasted(history) == sum(r["cost"] for r in history if r["outcome"] == "came_back")
