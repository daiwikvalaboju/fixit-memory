"""
The app's database: one SQLite file (data/runtime/fixit.db). SQLite is built into Python.

WHAT IS STORED
  flats       the building's flats (floor, water line, tenant...)
  workers     maintenance workers (trade, visit cost, active or not)
  complaints  every reported problem and its status: open -> assigned -> done
  repairs     every finished repair and whether the fix lasted
  settings    property name, analysis period, replacement-cost estimates

WHY A DATABASE INSTEAD OF A FILE: complaints must survive a page refresh, two clicks on "Submit"
must not create two complaints, and workers/flats must be editable from the Settings page.

Hindsight memory is separate (fixit/memory.py). The database is the exact record; memory is what
the AI remembers and reasons over.
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from . import config
from .config import DATA_DIR, log

STATUS_LABEL = {"open": "Waiting for a worker", "assigned": "Worker assigned", "done": "Completed"}
PRIORITIES = ["Low", "Normal", "Urgent"]
CATEGORY_LABEL = {"plumbing": "Plumbing (leaks, taps, drains, water)",
                  "electrical": "Electrical (power, switches, MCB)",
                  "appliance": "Appliance (geyser, AC, washing machine)",
                  "carpentry": "Carpentry (doors, locks, furniture)"}
TRADE_FOR = {"plumbing": "plumber", "electrical": "electrician",
             "appliance": "appliance technician", "carpentry": "carpenter"}

DEFAULT_SETTINGS = {
    "property_name": "My Building",
    "property_city": "",
    "analysis_months": 6,          # how far back insights look
    "repeat_min_visits": 3,        # same flat + same problem this many times = repeat problem
    "cluster_days": 30,            # several flats within this many days = possible shared cause
    "cluster_min_flats": 3,
    # Replacement-cost ESTIMATES used on the Repair or Replace page (customer can change them).
    "replace_cost": {"appliance": 9500, "plumbing": 2500, "electrical": 6000, "carpentry": 1800},
    "replace_item": {"appliance": "New geyser / appliance", "plumbing": "Replace the pipe section",
                     "electrical": "Rewire the circuit", "carpentry": "New lock / fitting"},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS flats (
    flat TEXT PRIMARY KEY, floor INTEGER NOT NULL, water_line INTEGER NOT NULL,
    geyser_installed INTEGER, tenant TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS workers (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, trade TEXT NOT NULL,
    visit_cost INTEGER NOT NULL DEFAULT 0, phone TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS complaints (
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, date TEXT NOT NULL, flat TEXT NOT NULL,
    category TEXT NOT NULL, description TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'Normal',
    status TEXT NOT NULL DEFAULT 'open', worker_id TEXT, advice TEXT, repair_id TEXT,
    request_token TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS repairs (
    id TEXT PRIMARY KEY, complaint_id TEXT, date TEXT NOT NULL, flat TEXT NOT NULL,
    category TEXT NOT NULL, description TEXT NOT NULL, worker_id TEXT NOT NULL,
    work_done TEXT NOT NULL, cost INTEGER NOT NULL, outcome TEXT NOT NULL CHECK (outcome IN ('fixed','came_back')));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

REPAIR_FIELDS = ["id", "date", "flat", "category", "description", "worker_id", "work_done", "cost", "outcome"]


class DataError(ValueError):
    """A problem with what the user typed. The message is shown to the user as-is."""


class Database:
    def __init__(self, path=None):
        self.path = path or config.DB_PATH     # looked up now, so tests can point it at a temporary file
        with self._con() as con:
            con.executescript(SCHEMA)

    @contextmanager
    def _con(self):
        # A new short connection per operation: safe with Streamlit's threads, and each `with` block
        # is one transaction (all changes saved together, or none if something fails).
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    # ------------------------------------------------------------ setup
    def is_empty(self) -> bool:
        with self._con() as con:
            return con.execute("SELECT COUNT(*) FROM flats").fetchone()[0] == 0

    def clear_all(self):
        """Remove every flat, worker, complaint and repair (settings are kept)."""
        with self._con() as con:
            for table in ("repairs", "complaints", "workers", "flats"):
                con.execute(f"DELETE FROM {table}")
        log.info("All data cleared")

    def load_demo(self):
        """Replace everything with the demo building (Green Meadows Residency) and its 4-month history."""
        building = json.loads((DATA_DIR / "building.json").read_text())
        workers = json.loads((DATA_DIR / "workers.json").read_text())
        history = json.loads((DATA_DIR / "history.json").read_text())
        with self._con() as con:
            for table in ("repairs", "complaints", "workers", "flats"):
                con.execute(f"DELETE FROM {table}")
            con.executemany("INSERT INTO flats VALUES (:flat,:floor,:water_line,:geyser_installed,:tenant)",
                            building["flats"])
            con.executemany("INSERT INTO workers (id,name,trade,visit_cost) VALUES (:id,:name,:trade,:visit_cost)",
                            workers)
            con.executemany(f"INSERT INTO repairs ({','.join(REPAIR_FIELDS)}) VALUES "
                            f"({','.join(':' + f for f in REPAIR_FIELDS)})", history)
        self.save_settings({"property_name": building["name"], "property_city": building["city"]})
        log.info("Demo data loaded: %d flats, %d workers, %d repairs", len(building["flats"]), len(workers), len(history))

    # ------------------------------------------------------------ settings
    def settings(self) -> dict:
        with self._con() as con:
            stored = {r["key"]: json.loads(r["value"]) for r in con.execute("SELECT key, value FROM settings")}
        merged = {**DEFAULT_SETTINGS, **stored}
        for key in ("replace_cost", "replace_item"):   # keep defaults for categories not saved yet
            merged[key] = {**DEFAULT_SETTINGS[key], **stored.get(key, {})}
        return merged

    def save_settings(self, values: dict):
        with self._con() as con:
            con.executemany("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            [(k, json.dumps(v)) for k, v in values.items()])

    # ------------------------------------------------------------ flats
    def flats(self) -> dict:
        with self._con() as con:
            rows = con.execute("SELECT * FROM flats ORDER BY floor, water_line").fetchall()
        return {r["flat"]: dict(r) for r in rows}

    def save_flat(self, flat: str, floor: int, water_line: int, geyser_installed: int | None, tenant: str):
        flat = str(flat).strip()
        if not flat:
            raise DataError("Please enter a flat number, for example 302.")
        if not (0 <= int(floor) <= 200):
            raise DataError(f"Floor for flat {flat} doesn't look right ({floor}).")
        if int(water_line) < 1:
            raise DataError(f"Water line for flat {flat} must be 1 or more.")
        with self._con() as con:
            con.execute("""INSERT INTO flats VALUES (?,?,?,?,?) ON CONFLICT(flat) DO UPDATE SET
                           floor=excluded.floor, water_line=excluded.water_line,
                           geyser_installed=excluded.geyser_installed, tenant=excluded.tenant""",
                        (flat, int(floor), int(water_line), geyser_installed, (tenant or "").strip()))

    # ------------------------------------------------------------ workers
    def workers(self, active_only=False) -> dict:
        sql = "SELECT * FROM workers" + (" WHERE active=1" if active_only else "") + " ORDER BY trade, name"
        with self._con() as con:
            return {r["id"]: dict(r) for r in con.execute(sql)}

    def add_worker(self, name: str, trade: str, visit_cost: int, phone: str = "") -> str:
        name = (name or "").strip()
        if not name:
            raise DataError("Please enter the worker's name.")
        if trade not in TRADE_FOR.values():
            raise DataError("Please choose what kind of work they do.")
        if int(visit_cost) < 0:
            raise DataError("Visit cost can't be negative.")
        with self._con() as con:
            numbers = [int(r[0][1:]) for r in con.execute("SELECT id FROM workers") if r[0][1:].isdigit()]
            wid = f"W{max(numbers, default=0) + 1}"
            con.execute("INSERT INTO workers (id,name,trade,visit_cost,phone) VALUES (?,?,?,?,?)",
                        (wid, name, trade, int(visit_cost), phone.strip()))
        log.info("Worker added %s", wid)
        return wid

    def update_worker(self, wid: str, name: str, visit_cost: int, phone: str, active: bool):
        if not (name or "").strip():
            raise DataError("A worker's name can't be empty.")
        with self._con() as con:
            con.execute("UPDATE workers SET name=?, visit_cost=?, phone=?, active=? WHERE id=?",
                        (name.strip(), int(visit_cost), (phone or "").strip(), int(bool(active)), wid))

    # ------------------------------------------------------------ complaints
    def add_complaint(self, flat, category, description, priority, day, token) -> tuple[str, bool]:
        """Saves a new complaint. Returns (complaint id, created?).
        `token` is unique per form: clicking Submit twice returns the first complaint instead of a copy."""
        description = (description or "").strip()
        if flat not in self.flats():
            raise DataError(f"Flat {flat} isn't in your building. Add it in Settings first.")
        if category not in TRADE_FOR:
            raise DataError("Please choose the type of problem.")
        if len(description) < 5:
            raise DataError("Please describe the problem in a few words, e.g. 'Water leaking under the sink'.")
        if priority not in PRIORITIES:
            raise DataError("Please choose a priority.")
        with self._con() as con:
            existing = con.execute("SELECT id FROM complaints WHERE request_token=?", (token,)).fetchone()
            if existing:
                return existing["id"], False
            numbers = [int(r[0].split("-")[1]) for r in con.execute("SELECT id FROM complaints")]
            cid = f"C-{max(numbers, default=1000) + 1}"
            con.execute("""INSERT INTO complaints (id, created_at, date, flat, category, description, priority,
                           request_token) VALUES (?,?,?,?,?,?,?,?)""",
                        (cid, datetime.now().isoformat(timespec="seconds"), str(day), flat, category,
                         description, priority, token))
        log.info("Complaint %s created for flat %s", cid, flat)
        return cid, True

    def save_advice(self, cid: str, advice: dict):
        with self._con() as con:
            con.execute("UPDATE complaints SET advice=? WHERE id=?", (json.dumps(advice), cid))

    def assign(self, cid: str, worker_id: str):
        with self._con() as con:
            row = con.execute("SELECT status FROM complaints WHERE id=?", (cid,)).fetchone()
            if row is None:
                raise DataError(f"Complaint {cid} was not found.")
            if row["status"] == "done":
                raise DataError(f"Complaint {cid} is already completed.")
            if con.execute("SELECT 1 FROM workers WHERE id=?", (worker_id,)).fetchone() is None:
                raise DataError("Please choose a worker.")
            con.execute("UPDATE complaints SET worker_id=?, status='assigned' WHERE id=?", (worker_id, cid))

    def complaint(self, cid: str) -> dict | None:
        with self._con() as con:
            row = con.execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
        return self._complaint_dict(row) if row else None

    def complaints(self, statuses=None) -> list[dict]:
        sql, args = "SELECT * FROM complaints", ()
        if statuses:
            sql += f" WHERE status IN ({','.join('?' * len(statuses))})"
            args = tuple(statuses)
        sql += " ORDER BY CASE priority WHEN 'Urgent' THEN 0 WHEN 'Normal' THEN 1 ELSE 2 END, created_at"
        with self._con() as con:
            return [self._complaint_dict(r) for r in con.execute(sql, args)]

    @staticmethod
    def _complaint_dict(row) -> dict:
        d = dict(row)
        d["advice"] = json.loads(d["advice"]) if d["advice"] else None
        return d

    def complete(self, cid: str, repair_id: str):
        with self._con() as con:
            con.execute("UPDATE complaints SET status='done', repair_id=? WHERE id=?", (repair_id, cid))

    # ------------------------------------------------------------ repairs
    def repairs(self) -> list[dict]:
        with self._con() as con:
            return [dict(r) for r in con.execute(
                f"SELECT {','.join(REPAIR_FIELDS)}, complaint_id FROM repairs ORDER BY date, id")]

    def add_repair(self, record: dict, complaint_id: str | None = None):
        with self._con() as con:
            con.execute(f"INSERT INTO repairs ({','.join(REPAIR_FIELDS)}, complaint_id) VALUES "
                        f"({','.join('?' * len(REPAIR_FIELDS))}, ?)",
                        [record[f] for f in REPAIR_FIELDS] + [complaint_id])

    def next_repair_id(self) -> str:
        with self._con() as con:
            numbers = [int(r[0][1:]) for r in con.execute("SELECT id FROM repairs") if r[0][1:].isdigit()]
        return f"R{max(numbers, default=0) + 1:04d}"

    def repair_log(self):
        """The agent was written for a simple log with all()/add()/next_id(); this gives it the database."""
        return _RepairLogView(self)


class _RepairLogView:
    def __init__(self, db: Database):
        self.db = db

    def all(self):
        return self.db.repairs()

    def add(self, record):
        self.db.add_repair(record, record.get("complaint_id"))

    def next_id(self):
        return self.db.next_repair_id()
