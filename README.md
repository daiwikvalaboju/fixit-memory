# 🔧 FixIt Memory

**A maintenance agent for apartment and PG managers that remembers every repair, learns which fixes actually last, and warns before things break.** Built on [Hindsight](https://github.com/vectorize-io/hindsight) agent memory.

> Flat 302 reports a leak. Without memory, the agent says *"send a plumber"*.
> With memory, it says: *"This is Flat 302's 3rd leak. Suresh replaced the tap washer twice and it came back both times. A similar damp-wall leak on the same water line was a corroded pipe joint, and Ravi fixed it for good. **Send Ravi, check the pipe.**"*

---

## The problem

Building managers handle hundreds of repair complaints. Nobody remembers which fix failed last month, which worker's repairs keep coming back, or that three flats on the same water line all complained this week. So the same wrong fix gets repeated, tenants get angry, and money is wasted on repeat visits.

## What FixIt does

| Feature | Example |
|---|---|
| 🧠 Smart suggestion | "3rd leak in Flat 302. Tap fixes failed twice. Send Ravi, check the pipe." |
| ✅ Learns from results | After each repair the manager taps **Fixed** or **Came back**; FixIt remembers it |
| 🔗 Spots patterns across flats | "Flats 107, 207, 507 on water line 7 all have low pressure: check the main valve" |
| 👷 Worker report card | "Ravi: 9/10 fixes lasted. Suresh: 4/10." Built from real outcomes |
| 🚨 Early warning | "Geyser in Flat 205 repaired 3 times. Replacing is cheaper than a 4th repair." |

---

## How Hindsight memory is used

All memory code is in one file: [`fixit/memory.py`](fixit/memory.py).

| Hindsight call | When | Why |
|---|---|---|
| `retain` | Every finished repair (and 4 months of history at setup) | Saves *who did what and whether it lasted*, with a **timestamp** and **tags** (`flat:302`, `line:2`, `worker:W2`, ...) |
| `recall` | Every new complaint | Two searches: this flat's own history (tag filter) + similar problems anywhere in the building |
| `reflect` | "Ask the agent" buttons | Thinks over *all* memories: real cause of a repeat problem, shared causes, each worker's strengths |

**The learning loop:** complaint → `recall` → LLM suggests worker → repair happens → outcome is `retain`ed → the next similar complaint gets a better answer.

**Log vs memory:** a plain repair log is used for exact counting (report card %, alert counts). Hindsight is used for remembering and reasoning, things a log can't do.

```mermaid
flowchart LR
    C[New complaint] --> R[recall<br/>Hindsight]
    R --> L[Groq LLM<br/>validated JSON]
    L --> S[Suggestion +<br/>What I remembered]
    S --> W[Repair done]
    W --> O[Fixed / Came back]
    O --> T[retain<br/>Hindsight]
    O --> G[(Repair log)]
    T -.smarter next time.-> R
    G --> I[Patterns, warnings,<br/>report card]
    I --> F[reflect<br/>Hindsight explains]
```

---

## Setup (about 15 minutes)

### 1. Install

```bash
git clone <your-repo-url> && cd fixit-memory
python -m venv .venv
# Windows:   .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # Mac/Linux: cp .env.example .env
```

Put your free Groq key in `.env` (get it at https://console.groq.com/keys).

### 2. Start Hindsight (pick one)

- **Local (needs Docker Desktop):** `docker compose up -d` → API at http://localhost:8888, memory UI at http://localhost:9999
- **Hindsight Cloud:** sign up, add promo code `MEMHACK1218` in billing, then put the API URL and key in `.env`

### 3. Load 4 months of repair history into memory

```bash
python scripts/seed_memory.py
```

### 4. Run the app

```bash
streamlit run app.py
```

### 5. (Optional) Measure memory OFF vs ON

```bash
python scripts/compare.py --limit 10   # quick
python scripts/compare.py              # full run, results appear in the app's "Proof" tab
```

### Tests (no keys needed)

```bash
python -m pytest -q
```

---

## The data (and why the results are honest)

`data/generate_data.py` creates **Green Meadows Residency** (50 flats, 6 workers) with 4 months of history (Jun–Sep 2026) and 2 months of new complaints (Oct–Nov 2026).

Each complaint has a **hidden real cause** (e.g. corroded pipe vs worn tap washer), and each worker has a **hidden skill level**. These live only in `data/truth.json`, which **the agent never reads**. The agent sees only what a real manager sees: the tenant's words, who went, what they wrote, and whether the problem came back.

`scripts/compare.py` plays "the real world": it uses the hidden truth to decide whether each fix lasts. Both runs (memory OFF and ON) get the same luck for the same complaint, and a failed fix comes back as a new complaint 6–20 days later.

Hidden facts the agent has to discover by itself:
- Water line 2 has old, corroding pipes
- Water line 7's main valve blocks now and then (several flats complain at once)
- Floor 4 wiring overloads
- Flats 205 and 408 have very old geysers
- Suresh only ever changes tap washers; Naresh only ever swaps MCBs

---

## Project structure

```
fixit-memory/
├── app.py                 # Streamlit page: 4 tabs + Memory ON/OFF switch
├── fixit/
│   ├── memory.py          # ALL Hindsight calls (retain / recall / reflect)
│   ├── agent.py           # suggest() and record_result(): the learning loop
│   ├── llm.py             # Groq + JSON validation + retries
│   ├── insights.py        # patterns, early warnings, report card (exact counting)
│   ├── store.py           # repair log + data loading
│   ├── seed.py            # loads history into log + memory
│   └── config.py          # settings from .env
├── scripts/
│   ├── seed_memory.py     # step 3
│   └── compare.py         # memory OFF vs ON simulation
├── data/                  # generated building, workers, history, complaints
├── tests/test_fixit.py    # offline tests with fake Hindsight + fake LLM
└── docker-compose.yml     # local Hindsight server using Groq
```

## Reliability

- The LLM must return JSON matching a Pydantic schema **and** pick a worker of the right trade. If not, it is told what was wrong and retried (3 times).
- If the LLM still fails, a backup rule picks the worker with the best real success rate from the log, and the UI says so.
- If Hindsight is down, the agent still answers (without history) and says so clearly.
- Unknown flats, empty descriptions and invalid results are rejected.

## Built with

[Hindsight](https://hindsight.vectorize.io/) · [Groq](https://groq.com/) (`openai/gpt-oss-120b`) · Streamlit · Python
