"""
Streamlit lead scoring dashboard.

Usage:
    streamlit run leadgen/dashboard.py
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

DB_PATH = Path(__file__).parent / "eval_log.db"

# ── Page config ───────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Lead Scoring Dashboard",
    page_icon="📊",
    layout="wide",
)

st.title("Demand Gen Lead Scoring")
st.caption(
    "Ranked leads from the latest scoring run. "
    "Re-run `score_leads.py` to refresh scores."
)

# ── Guard: no DB yet ─────────────────────────────────────────────────────────

if not DB_PATH.exists():
    st.warning(
        "No `eval_log.db` found. Run `python -m leadgen.score_leads` first."
    )
    st.stop()

# ── Load data ────────────────────────────────────────────────────────────────

@st.cache_data(ttl=30)
def load_data() -> pd.DataFrame:
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(
        """
        SELECT
            contact_name   AS "Name",
            company        AS "Company",
            industry       AS "Industry",
            score          AS "Score",
            justification  AS "Justification",
            run_at         AS "Last Run",
            COALESCE(human_feedback, '') AS "Feedback"
        FROM scoring_runs
        WHERE id IN (
            SELECT MAX(id) FROM scoring_runs GROUP BY contact_id
        )
        ORDER BY score DESC
        """,
        conn,
    )
    conn.close()
    return df


df = load_data()

if df.empty:
    st.info("No scoring runs yet. Run `python -m leadgen.score_leads` to populate.")
    st.stop()

# ── KPI tiles ────────────────────────────────────────────────────────────────

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Leads", len(df))
col2.metric("Avg Score", f"{df['Score'].mean():.1f} / 10")
col3.metric("High-fit (≥ 7)", int((df["Score"] >= 7).sum()))
col4.metric("Needs Review (≤ 3)", int((df["Score"] <= 3).sum()))

st.divider()

# ── Score colour coding ───────────────────────────────────────────────────────

def _colour_score(val: int) -> str:
    if val >= 8:
        return "background-color: #d4edda; color: #155724"
    if val >= 5:
        return "background-color: #fff3cd; color: #856404"
    return "background-color: #f8d7da; color: #721c24"


# ── Filters ───────────────────────────────────────────────────────────────────

with st.expander("Filters", expanded=False):
    industries = ["All"] + sorted(df["Industry"].unique().tolist())
    selected_industry = st.selectbox("Industry", industries)
    min_score = st.slider("Minimum score", 1, 10, 1)

filtered = df.copy()
if selected_industry != "All":
    filtered = filtered[filtered["Industry"] == selected_industry]
filtered = filtered[filtered["Score"] >= min_score]

# ── Ranked table ──────────────────────────────────────────────────────────────

st.subheader(f"Ranked Leads ({len(filtered)} shown)")
st.dataframe(
    filtered.style.applymap(_colour_score, subset=["Score"]),
    use_container_width=True,
    hide_index=True,
)

# ── Score distribution ────────────────────────────────────────────────────────

st.divider()
st.subheader("Score Distribution")
dist = df["Score"].value_counts().sort_index().rename_axis("Score").reset_index(name="Count")
st.bar_chart(dist.set_index("Score"))

# ── Human feedback ────────────────────────────────────────────────────────────

st.divider()
st.subheader("Submit Human Feedback")

selected_name = st.selectbox("Select a lead", df["Name"].tolist())
feedback = st.radio(
    "Your assessment",
    ["thumbs_up", "thumbs_down"],
    format_func=lambda x: "👍 Good score" if x == "thumbs_up" else "👎 Bad score",
    horizontal=True,
)

if st.button("Submit Feedback"):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        UPDATE scoring_runs
        SET human_feedback = ?
        WHERE contact_name = ?
          AND id = (
              SELECT id FROM scoring_runs
              WHERE contact_name = ?
              ORDER BY run_at DESC
              LIMIT 1
          )
        """,
        (feedback, selected_name, selected_name),
    )
    conn.commit()
    conn.close()
    st.success(f"Feedback saved for {selected_name}.")
    st.cache_data.clear()
    st.rerun()

# ── Raw log inspector ─────────────────────────────────────────────────────────

st.divider()
with st.expander("Raw Eval Log (all runs)"):
    conn = sqlite3.connect(DB_PATH)
    raw = pd.read_sql_query(
        "SELECT * FROM scoring_runs ORDER BY run_at DESC LIMIT 200", conn
    )
    conn.close()
    st.dataframe(raw, use_container_width=True, hide_index=True)
