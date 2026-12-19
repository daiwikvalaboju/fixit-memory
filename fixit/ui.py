"""
FixIt's design system: colours, text styles, cards, labels and charts, used by every page.

WHY ONE FILE: every page looks the same because every page builds from these pieces.
Charts use Altair, which comes with Streamlit (no extra install).

Three kinds of information are always labelled so customers know what to trust:
  📊 Recorded  - counted from your own repair records
  🤖 AI        - a suggestion written by the AI assistant
  🧮 Estimate  - a calculation that uses an assumption (the assumption is always shown)
"""

import html

import altair as alt
import pandas as pd
import streamlit as st

INDIGO, SLATE, MUTED, BORDER = "#4F46E5", "#0F172A", "#64748B", "#E2E8F0"
GREEN, RED, AMBER = "#16A34A", "#DC2626", "#D97706"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, button, input, textarea, select {{font-family: 'Inter', system-ui, sans-serif;}}
.block-container {{padding-top: 2rem; padding-bottom: 3rem; max-width: 1240px;}}
h1, h2, h3, h4 {{color: {SLATE}; letter-spacing: -0.01em;}}
[data-testid="stSidebar"] {{background: #FFFFFF; border-right: 1px solid {BORDER};}}

.fx-header h1 {{font-size: 1.75rem; font-weight: 700; margin: 0 0 4px 0;}}
.fx-header p {{color: {MUTED}; font-size: 1rem; margin: 0 0 18px 0; max-width: 760px;}}
.fx-section {{margin: 26px 0 10px 0;}}
.fx-section h3 {{font-size: 1.15rem; font-weight: 650; margin: 0;}}
.fx-section p {{color: {MUTED}; font-size: .9rem; margin: 2px 0 0 0;}}

.fx-kpi {{background: #fff; border: 1px solid {BORDER}; border-radius: 14px; padding: 16px 18px; height: 100%;}}
.fx-kpi .lbl {{color: {MUTED}; font-size: .82rem; font-weight: 500;}}
.fx-kpi .val {{color: {SLATE}; font-size: 1.7rem; font-weight: 700; line-height: 1.25; margin-top: 4px;}}
.fx-kpi .sub {{color: {MUTED}; font-size: .78rem; margin-top: 2px;}}
.fx-kpi.good .val {{color: {GREEN};}} .fx-kpi.bad .val {{color: {RED};}} .fx-kpi.warn .val {{color: {AMBER};}}

.fx-card {{background: #fff; border: 1px solid {BORDER}; border-radius: 14px; padding: 18px 20px; margin-bottom: 12px;}}
.fx-card.accent {{border-left: 4px solid {INDIGO};}}
.fx-card.muted {{background: #F8FAFC;}}
.fx-card .title {{font-weight: 650; color: {SLATE}; font-size: 1rem;}}
.fx-card .meta {{color: {MUTED}; font-size: .85rem; margin-top: 2px;}}
.fx-label {{color: {MUTED}; font-size: .72rem; font-weight: 600; text-transform: uppercase; letter-spacing: .06em; margin-top: 12px;}}

.fx-tag {{display: inline-block; font-size: .72rem; font-weight: 600; padding: 2px 8px; border-radius: 6px; margin-left: 6px; vertical-align: middle;}}
.fx-tag.fact {{background: #EFF6FF; color: #1D4ED8;}}
.fx-tag.ai {{background: #F5F3FF; color: #6D28D9;}}
.fx-tag.estimate {{background: #FFF7ED; color: #C2410C;}}
.fx-pill {{display: inline-block; font-size: .75rem; font-weight: 600; padding: 2px 10px; border-radius: 999px; margin-right: 4px;}}
.fx-pill.grey {{background: #F1F5F9; color: #475569;}} .fx-pill.blue {{background: #EEF2FF; color: #4338CA;}}
.fx-pill.green {{background: #DCFCE7; color: #166534;}} .fx-pill.red {{background: #FEE2E2; color: #991B1B;}}
.fx-pill.amber {{background: #FEF3C7; color: #92400E;}}

.fx-worker {{display: flex; align-items: center; gap: 12px; margin-top: 10px;}}
.fx-avatar {{width: 44px; height: 44px; border-radius: 50%; background: #EEF2FF; color: {INDIGO};
            display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 1.1rem; flex-shrink: 0;}}
.fx-worker .name {{font-weight: 650; font-size: 1.1rem; color: {SLATE};}}
.fx-worker .trade {{color: {MUTED}; font-size: .85rem;}}

.fx-mem {{border: 1px solid {BORDER}; border-radius: 10px; padding: 10px 12px; margin-bottom: 8px; font-size: .86rem; color: #334155; background: #fff;}}
.fx-mem.good {{border-left: 4px solid {GREEN};}} .fx-mem.bad {{border-left: 4px solid {RED};}}

.fx-empty {{text-align: center; padding: 36px 20px; border: 1px dashed #CBD5E1; border-radius: 14px; background: #fff;}}
.fx-empty .icon {{font-size: 2rem;}} .fx-empty .title {{font-weight: 650; margin-top: 6px; color: {SLATE};}}
.fx-empty .text {{color: {MUTED}; font-size: .9rem; margin-top: 4px;}}

.fx-steps {{display: flex; gap: 8px; margin: 4px 0 16px 0; flex-wrap: wrap;}}
.fx-step {{font-size: .8rem; padding: 4px 12px; border-radius: 999px; background: #F1F5F9; color: #64748B; font-weight: 600;}}
.fx-step.on {{background: #EEF2FF; color: {INDIGO};}} .fx-step.done {{background: #DCFCE7; color: #166534;}}

.fx-verdict {{border-radius: 14px; padding: 16px 20px; font-weight: 600; font-size: 1.05rem; margin-bottom: 12px;}}
.fx-verdict.replace {{background: #FEF3C7; color: #92400E;}} .fx-verdict.repair {{background: #DCFCE7; color: #166534;}}
.fx-verdict.none {{background: #F1F5F9; color: #475569;}}

@media (max-width: 640px) {{ .fx-kpi .val {{font-size: 1.35rem;}} .fx-header h1 {{font-size: 1.4rem;}} }}
</style>
"""

TAGS = {"fact": "📊 Recorded", "ai": "🤖 AI suggestion", "estimate": "🧮 Estimate"}


def esc(text) -> str:
    """WHY: text typed by users or written by the AI is shown as HTML, so it must be escaped."""
    return html.escape(str(text))


def apply_css():
    st.markdown(CSS, unsafe_allow_html=True)


def nice_date(iso: str) -> str:
    """'2026-12-18' -> '18 Dec 2026' (easier to read than the computer format)."""
    from datetime import date as _date
    try:
        return _date.fromisoformat(str(iso)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(iso)


def html_block(content: str):
    # Markdown treats indented lines as code, so squash the HTML onto one line first.
    st.markdown("".join(line.strip() for line in content.splitlines()), unsafe_allow_html=True)


def card(content: str, cls: str = ""):
    html_block(f'<div class="fx-card {cls}">{content}</div>')


def tag(kind: str) -> str:
    return f'<span class="fx-tag {kind}">{TAGS[kind]}</span>'


def pill(text: str, tone: str = "grey") -> str:
    return f'<span class="fx-pill {tone}">{esc(text)}</span>'


STATUS_TONE = {"open": "amber", "assigned": "blue", "done": "green"}
PRIORITY_TONE = {"Urgent": "red", "Normal": "grey", "Low": "grey"}


def page_header(title: str, subtitle: str):
    html_block(f'<div class="fx-header"><h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div>')


def section(title: str, subtitle: str = "", kind: str | None = None):
    badge = tag(kind) if kind else ""
    sub = f"<p>{esc(subtitle)}</p>" if subtitle else ""
    html_block(f'<div class="fx-section"><h3>{esc(title)}{badge}</h3>{sub}</div>')


def kpi(col, label: str, value, sub: str = "", tone: str = ""):
    col.markdown(f'<div class="fx-kpi {tone}"><div class="lbl">{esc(label)}</div>'
                 f'<div class="val">{esc(value)}</div><div class="sub">{esc(sub)}</div></div>',
                 unsafe_allow_html=True)


def empty_state(icon: str, title: str, text: str):
    html_block(f'<div class="fx-empty"><div class="icon">{icon}</div><div class="title">{esc(title)}</div>'
               f'<div class="text">{esc(text)}</div></div>')


def steps(labels: list[str], current: int):
    parts = []
    for i, label in enumerate(labels):
        cls = "done" if i < current else ("on" if i == current else "")
        parts.append(f'<span class="fx-step {cls}">{"✓ " if i < current else f"{i + 1}. "}{esc(label)}</span>')
    html_block(f'<div class="fx-steps">{"".join(parts)}</div>')


def worker_block(worker: dict, extra: str = "") -> str:
    return (f'<div class="fx-worker"><div class="fx-avatar">{esc(worker["name"][0])}</div>'
            f'<div><div class="name">{esc(worker["name"])}</div>'
            f'<div class="trade">{esc(worker["trade"].title())} · visit ₹{worker["visit_cost"]:,}{extra}</div></div></div>')


def advice_card(advice: dict, workers: dict, title: str = "FixIt suggests", compact: bool = False):
    """The AI's suggestion for a complaint. `advice` is what we saved with the complaint."""
    w = workers.get(advice["worker_id"])
    if w is None:
        return
    replace = ('<div style="margin-top:10px">' + pill("💡 Consider replacing instead of repairing again", "amber")
               + '</div>' if advice.get("replace") else "")
    reason = "" if compact else f'<div class="fx-label">Why</div><div style="color:#334155">{esc(advice["reason"])}</div>'
    kind = "fact" if advice.get("fallback") else "ai"
    card(f'<div class="title">{esc(title)}{tag(kind)}</div>{worker_block(w)}{replace}'
         f'<div class="fx-label">What to check</div><div>{esc(advice["what_to_check"])}</div>{reason}', "accent")


def memory_item(text: str):
    """One past repair FixIt remembered. Green edge = fix lasted, red edge = problem came back."""
    if "NOT FIXED" in text:
        cls, label = "bad", pill("Came back", "red")
    elif "FIXED" in text:
        cls, label = "good", pill("Fix lasted", "green")
    else:
        cls, label = "", ""
    html_block(f'<div class="fx-mem {cls}">{label} {esc(text)}</div>')


# ---------------------------------------------------------------- charts (all from real records)
def monthly_chart(rows):
    """Repairs per month, split into 'fix lasted' and 'came back'."""
    df = pd.DataFrame(rows)
    long = pd.concat([
        pd.DataFrame({"Month": df["month"], "Result": "Fix lasted", "Repairs": df["fixed"]}),
        pd.DataFrame({"Month": df["month"], "Result": "Came back", "Repairs": df["came_back"]}),
    ])
    return alt.Chart(long).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        x=alt.X("Month:N", title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Repairs:Q", title="Repairs"),
        color=alt.Color("Result:N", scale=alt.Scale(domain=["Fix lasted", "Came back"], range=[GREEN, RED]),
                        legend=alt.Legend(orient="top", title=None)),
        tooltip=["Month", "Result", "Repairs"],
    ).properties(height=260)


def category_chart(records):
    """How often each kind of problem was repaired."""
    df = pd.DataFrame(records)
    counts = df.groupby("category").agg(Repairs=("id", "count"),
                                        CameBack=("outcome", lambda s: int((s == "came_back").sum()))).reset_index()
    counts["Problem"] = counts["category"].str.title()
    return alt.Chart(counts).mark_bar(cornerRadiusEnd=4, color=INDIGO).encode(
        x=alt.X("Repairs:Q", title="Repairs"),
        y=alt.Y("Problem:N", sort="-x", title=None),
        tooltip=["Problem", "Repairs", alt.Tooltip("CameBack:Q", title="Came back")],
    ).properties(height=200)


def status_chart(counts: dict):
    df = pd.DataFrame({"Status": list(counts), "Jobs": list(counts.values())})
    return alt.Chart(df).mark_arc(innerRadius=55).encode(
        theta="Jobs:Q",
        color=alt.Color("Status:N", scale=alt.Scale(domain=["Waiting for a worker", "Worker assigned", "Completed"],
                                                    range=[AMBER, INDIGO, GREEN]),
                        legend=alt.Legend(orient="right", title=None)),
        tooltip=["Status", "Jobs"],
    ).properties(height=220)


def worker_chart(rows):
    df = pd.DataFrame([r for r in rows if r["enough_data"]])
    if df.empty:
        return None
    return alt.Chart(df).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("success:Q", title="Fixes that lasted (%)", scale=alt.Scale(domain=[0, 100])),
        y=alt.Y("name:N", sort="-x", title=None),
        color=alt.condition("datum.success >= 70", alt.value(GREEN), alt.value(RED)),
        tooltip=[alt.Tooltip("name:N", title="Worker"), alt.Tooltip("trade:N", title="Trade"),
                 alt.Tooltip("jobs:Q", title="Jobs"), alt.Tooltip("success:Q", title="Lasted %")],
    ).properties(height=max(160, 38 * len(df)))


METRICS = {"Repairs": "repairs", "Came back": "came_back", "Money spent (₹)": "spent"}


def building_map(rows, metric_label: str):
    """Floors x water lines. Darker = more trouble. A dark column = a whole water line has a problem."""
    df = pd.DataFrame(rows)
    field = METRICS[metric_label]
    base = alt.Chart(df).encode(
        x=alt.X("water_line:O", title="Water line", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("floor:O", title="Floor", sort="descending"),
    )
    tiles = base.mark_rect(cornerRadius=6, stroke="white", strokeWidth=3).encode(
        color=alt.Color(f"{field}:Q", title=metric_label, scale=alt.Scale(scheme="orangered")),
        tooltip=[alt.Tooltip("flat:N", title="Flat"), alt.Tooltip("tenant:N", title="Tenant"),
                 alt.Tooltip("repairs:Q", title="Repairs"), alt.Tooltip("came_back:Q", title="Came back"),
                 alt.Tooltip("spent:Q", title="Spent (₹)", format=","),
                 alt.Tooltip("top_problem:N", title="Most common problem")],
    )
    threshold = max(df[field].max(), 1) * 0.55
    labels = base.mark_text(fontSize=12, fontWeight="bold").encode(
        text="flat:N",
        color=alt.condition(f"datum.{field} > {threshold}", alt.value("white"), alt.value("#334155")),
    )
    return (tiles + labels).properties(height=max(200, 62 * df["floor"].nunique()))


def flat_timeline(records, workers):
    """Every repair of one flat on a timeline. Green = fix lasted, red = problem came back."""
    df = pd.DataFrame([dict(r, worker=workers.get(r["worker_id"], {}).get("name", r["worker_id"]),
                            result="Fix lasted" if r["outcome"] == "fixed" else "Came back") for r in records])
    df["date"] = pd.to_datetime(df["date"])
    return alt.Chart(df).mark_circle(size=280, opacity=.95, stroke="white", strokeWidth=2).encode(
        x=alt.X("date:T", title=None),
        y=alt.Y("category:N", title=None),
        color=alt.Color("result:N", title=None, scale=alt.Scale(domain=["Fix lasted", "Came back"], range=[GREEN, RED]),
                        legend=alt.Legend(orient="top")),
        tooltip=[alt.Tooltip("date:T", title="Date"), alt.Tooltip("worker:N", title="Worker"),
                 alt.Tooltip("work_done:N", title="What was done"), alt.Tooltip("cost:Q", title="Cost (₹)"),
                 alt.Tooltip("result:N", title="Result")],
    ).properties(height=max(120, 64 * df["category"].nunique()))
