"""
Everything that talks to Hindsight lives in this ONE file.

WHY ONE FILE: if Hindsight's API changes, or a judge asks "show me how you use memory",
there is exactly one place to look.

The 3 Hindsight operations we use:
  retain  -> save one finished repair as a memory
  recall  -> find past repairs related to a new complaint
  reflect -> ask Hindsight to think over ALL memories (patterns, worker strengths)
"""

import logging
from concurrent.futures import ThreadPoolExecutor

from hindsight_client import Hindsight

from .config import log, settings

# WHY: the Hindsight library prints harmless "Unclosed client session" warnings that scare users.
logging.getLogger("asyncio").setLevel(logging.CRITICAL)

BANK_MISSION = (
    "You are the maintenance memory of an apartment building. Remember which problems happen "
    "in which flats, floors and water lines, what each worker did, and whether the fix lasted "
    "or the problem came back. Pay special attention to repeated failures."
)


def repair_to_text(record: dict, flat: dict, worker: dict) -> str:
    """Turn a repair record into one clear sentence.
    WHY: Hindsight extracts facts from text, so we write it the way a careful manager would."""
    result = ("FIXED - the problem did not come back" if record["outcome"] == "fixed"
              else "NOT FIXED - the same problem came back later")
    return (
        f"On {record['date']}, Flat {record['flat']} (floor {flat['floor']}, water line "
        f"{flat['water_line']}) reported a {record['category']} problem: \"{record['description']}\". "
        f"{worker['name']} ({worker['trade']}) attended. Work done: {record['work_done']} "
        f"Cost: Rs {record['cost']}. Result: {result}."
    )


def repair_tags(record: dict, flat: dict) -> list[str]:
    """Tags let us filter memories later, e.g. only this flat's history."""
    return [
        f"flat:{record['flat']}",
        f"line:{flat['water_line']}",
        f"floor:{flat['floor']}",
        f"category:{record['category']}",
        f"worker:{record['worker_id']}",
    ]


class BuildingMemory:
    def __init__(self, bank_id: str = settings.bank_id, client: Hindsight | None = None):
        self.bank_id = bank_id
        self.last_error = None           # the most recent technical error (shown in Settings, logged)
        # WHY timeout=60: a slow network must not freeze the app for 5 minutes (the library default).
        self.client = client or Hindsight(base_url=settings.hindsight_url,
                                          api_key=settings.hindsight_api_key, timeout=60)
        # WHY one worker thread: the Hindsight library ties its network connection to the thread that
        # first used it, but Streamlit runs every click on a different thread ("Timeout context manager
        # should be used inside a task"). Sending every call through this one thread avoids that.
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hindsight")

    def _call(self, fn, **kwargs):
        return self._worker.submit(fn, **kwargs).result(timeout=150)

    # ---------------------------------------------------------------- setup
    def is_online(self) -> bool:
        try:
            self._call(self.client.get_version)
            self.last_error = None
            return True
        except Exception as e:
            self.last_error = f"{e.__class__.__name__}: {e}"
            log.warning("Hindsight not reachable at %s: %s", settings.hindsight_url, self.last_error)
            return False

    def ensure_bank(self):
        """Create the memory bank with a mission. If it already exists, that's fine."""
        try:
            self._call(self.client.create_bank, bank_id=self.bank_id, name="Building repairs", mission=BANK_MISSION)
        except Exception as e:  # usually "bank already exists"; logged in case it's something else
            log.info("create_bank(%s) did not create a new bank: %s", self.bank_id, e)

    # ---------------------------------------------------------------- retain
    def remember_repair(self, record: dict, flat: dict, worker: dict):
        self._call(
            self.client.retain,
            bank_id=self.bank_id,
            content=repair_to_text(record, flat, worker),
            timestamp=f"{record['date']}T10:00:00Z",   # WHY: lets recall understand "recently"
            context="repair record",
            document_id=record["id"],                   # WHY: saving the same repair twice updates it
            tags=repair_tags(record, flat),
            metadata={"repair_id": record["id"], "outcome": record["outcome"]},
        )

    def remember_many(self, items: list[tuple[dict, dict, dict]], batch_size: int = 20):
        """Bulk-load history. items = [(record, flat, worker), ...]"""
        for start in range(0, len(items), batch_size):
            chunk = items[start:start + batch_size]
            self._call(self.client.retain_batch, bank_id=self.bank_id, items=[
                {
                    "content": repair_to_text(r, f, w),
                    "timestamp": f"{r['date']}T10:00:00Z",
                    "context": "repair record",
                    "document_id": r["id"],
                    "tags": repair_tags(r, f),
                    "metadata": {"repair_id": r["id"], "outcome": r["outcome"]},
                } for r, f, w in chunk
            ])

    # ---------------------------------------------------------------- recall
    def recall_for_complaint(self, complaint: dict, flat: dict, limit: int = 12) -> list[dict]:
        """Two searches, merged:
        1) this flat's own history (filtered by tag)
        2) similar problems anywhere in the building (same water line, same kind of problem)"""
        own = self._call(
            self.client.recall,
            bank_id=self.bank_id,
            query=f"Past {complaint['category']} problems in Flat {complaint['flat']} and whether the fixes lasted",
            tags=[f"flat:{complaint['flat']}"], tags_match="any", budget="mid",
            query_timestamp=f"{complaint['date']}T10:00:00Z",
        )
        similar = self._call(
            self.client.recall,
            bank_id=self.bank_id,
            query=(f"{complaint['category']} problem like \"{complaint['description']}\" on water line "
                   f"{flat['water_line']} or floor {flat['floor']}. Which worker's fix lasted and what was the real cause?"),
            budget="mid",
            query_timestamp=f"{complaint['date']}T10:00:00Z",
        )
        seen, memories = set(), []
        for result in list(own.results) + list(similar.results):
            if result.id in seen:
                continue
            seen.add(result.id)
            memories.append({"text": result.text, "when": result.occurred_start or result.mentioned_at})
        return memories[:limit]

    # ---------------------------------------------------------------- reflect
    def reflect(self, question: str) -> str:
        return self._call(self.client.reflect, bank_id=self.bank_id, query=question, budget="mid").text
