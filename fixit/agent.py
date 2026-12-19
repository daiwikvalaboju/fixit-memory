"""
The FixIt agent: complaint in -> suggestion out -> result saved -> smarter next time.

    suggest()        recall memories -> ask LLM -> validated suggestion
    record_result()  write the outcome to the log + retain it in Hindsight (this is the learning)
"""

from dataclasses import dataclass, field

from pydantic import BaseModel

from .config import log
from .insights import worker_success_rates
from .llm import LLMError, ask_json, friendly_ai_error
from .memory import BuildingMemory

TRADE_FOR = {"plumbing": "plumber", "electrical": "electrician",
             "appliance": "appliance technician", "carpentry": "carpenter"}


class Suggestion(BaseModel):
    """The exact JSON shape the LLM must return. Pydantic rejects anything else."""
    worker_id: str
    what_to_check: str
    replace_instead_of_repair: bool = False
    reason: str


@dataclass
class AgentAnswer:
    suggestion: Suggestion
    memories: list = field(default_factory=list)   # what the agent remembered (shown in the UI)
    used_memory: bool = False
    fallback: bool = False                          # True if the LLM failed and we used the backup rule
    note: str = ""


SYSTEM_PROMPT = """You are the maintenance assistant for an apartment building.
For each new complaint you choose which worker to send and what they should check.

Rules:
- Only choose a worker whose trade matches the complaint.
- Use the PAST REPAIR MEMORIES. If a worker's fix for a similar problem CAME BACK, do not repeat
  the same fix; prefer the worker whose fix LASTED, and tell them to check the deeper cause.
- If the same appliance was repaired again and again and kept failing, consider replacing it.
- In "reason", mention the specific past repairs (date, flat, worker) you relied on.
  If there are no memories, say you are deciding without history.
- Reply with ONLY a JSON object:
{"worker_id": "...", "what_to_check": "...", "replace_instead_of_repair": false, "reason": "..."}"""


class FixItAgent:
    def __init__(self, llm, memory: BuildingMemory | None, flats: dict, workers: dict, log):
        self.llm = llm
        self.memory = memory
        self.flats = flats
        self.workers = workers
        self.log = log

    # ---------------------------------------------------------------- suggest
    def suggest(self, complaint: dict, use_memory: bool = True) -> AgentAnswer:
        flat = self._flat(complaint["flat"])
        trade = TRADE_FOR.get(complaint["category"])
        if trade is None:
            raise ValueError(f"Unknown category: {complaint['category']}")
        if not any(w["trade"] == trade for w in self._active()):
            raise ValueError(f"You have no active {trade}. Add one on the Settings page first.")

        memories, note = [], ""
        if use_memory and self.memory is not None:
            try:
                memories = self.memory.recall_for_complaint(complaint, flat)
            except Exception as e:  # memory down -> still answer, but say so honestly
                log.warning("recall failed: %s", e)
                note = "FixIt couldn't reach its memory, so this advice is based on the complaint only."

        if self.llm is None:
            return AgentAnswer(self._backup_choice(trade), memories, bool(memories), fallback=True,
                               note="AI advice is switched off (no AI key). FixIt picked the worker with the best record.")
        try:
            suggestion = ask_json(self.llm, SYSTEM_PROMPT, self._prompt(complaint, flat, memories),
                                  Suggestion, check=lambda s: self._check(s, trade))
            return AgentAnswer(suggestion, memories, bool(memories), note=note)
        except LLMError as e:
            log.warning("AI suggestion failed: %s", e)
            return AgentAnswer(self._backup_choice(trade), memories, bool(memories), fallback=True,
                               note=f"{friendly_ai_error(e)} Meanwhile, FixIt picked the worker with the best record.")

    def _active(self):
        """Workers who can be sent (Settings can mark a worker inactive)."""
        return [w for w in self.workers.values() if w.get("active", 1)]

    def _prompt(self, complaint, flat, memories):
        workers = "\n".join(f"- {w['id']}: {w['name']} ({w['trade']}, visit Rs {w['visit_cost']})"
                            for w in self._active())
        if memories:
            mem_text = "\n".join(f"[{i}] {m['text']}" for i, m in enumerate(memories, 1))
        else:
            mem_text = "No past repair records available."
        return (
            f"NEW COMPLAINT ({complaint['date']})\n"
            f"Flat {complaint['flat']}: floor {flat['floor']}, water line {flat['water_line']}, "
            f"geyser installed {flat['geyser_installed']}\n"
            f"Category: {complaint['category']}\nTenant says: \"{complaint['description']}\"\n\n"
            f"WORKERS\n{workers}\n\nPAST REPAIR MEMORIES\n{mem_text}"
        )

    def _check(self, s: Suggestion, trade: str):
        """Extra rule Pydantic can't know: the worker must exist and have the right trade."""
        worker = self.workers.get(s.worker_id)
        if worker is None:
            return f"worker_id '{s.worker_id}' does not exist. Use one of {[w['id'] for w in self._active()]}."
        if not worker.get("active", 1):
            return f"{worker['name']} is no longer active. Choose another worker."
        if worker["trade"] != trade:
            return f"{worker['name']} is a {worker['trade']}, but this complaint needs a {trade}."
        return None

    def _backup_choice(self, trade):
        """If the LLM fails 3 times: pick the worker of this trade with the best real success rate
        from the log (no hardcoded names). If there's no history, pick the cheapest."""
        candidates = [w for w in self._active() if w["trade"] == trade]
        rates = worker_success_rates(self.log.all())
        best = max(candidates, key=lambda w: (rates.get(w["id"], -1), -w["visit_cost"]))
        return Suggestion(worker_id=best["id"], what_to_check="Inspect and fix the reported problem.",
                          reason="Chosen by a simple rule: this worker has the best record for this kind of job.")

    # ---------------------------------------------------------------- learn
    def record_result(self, complaint, worker_id, work_done, outcome, cost, learn=True, complaint_id=None) -> dict:
        """Save the outcome. `learn=True` also retains it in Hindsight - this is how the agent improves.
        The returned record has `_remembered` = True/False so the page can say whether memory was updated."""
        if outcome not in ("fixed", "came_back"):
            raise ValueError("outcome must be 'fixed' or 'came_back'")
        if worker_id not in self.workers:
            raise ValueError(f"Unknown worker {worker_id}")
        if int(cost) < 0:
            raise ValueError("Cost can't be negative.")
        flat = self._flat(complaint["flat"])
        record = {
            "id": self.log.next_id(), "date": complaint["date"], "flat": complaint["flat"],
            "category": complaint["category"], "description": complaint["description"],
            "worker_id": worker_id, "work_done": (work_done or "").strip() or "Attended the complaint.",
            "cost": int(cost), "outcome": outcome,
        }
        if complaint_id:
            record["complaint_id"] = complaint_id
        self.log.add(record)                   # the exact record is saved first, always
        remembered = False
        if learn and self.memory is not None:
            try:
                self.memory.remember_repair(record, flat, self.workers[worker_id])
                remembered = True
            except Exception as e:             # saved in the database; memory can be reloaded later
                log.warning("retain failed for %s: %s", record["id"], e)
        return {**record, "_remembered": remembered}

    def _flat(self, number):
        flat = self.flats.get(str(number).strip())
        if flat is None:
            raise ValueError(f"Flat {number} does not exist in this building.")
        return flat
