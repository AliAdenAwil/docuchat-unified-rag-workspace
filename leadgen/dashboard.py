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

from leadgen.eval_log import set_feedback

DB_PATH = Path(__file__).parent / "eval_log.db"
CLUSTERS_PATH = Path(__file__).parent / "lead_clusters_latest.csv"

# ── Page config ───────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Lead Scoring Dashboard",
    page_icon="📊",
    layout="wide",
)

st.title("Demand Gen Lead Scoring")
st.caption(
    "Ranked leads from the latest scoring run. "
    "Use `python -m leadgen.daily_rerun --loop` for automatic daily refreshes."
)

# ── Guard: no DB yet ─────────────────────────────────────────────────────────

if not DB_PATH.exists():
    st.warning(
        "No `eval_log.db` found. Run `python -m leadgen.daily_rerun --once --force` first."
    )
    st.stop()

# ── Load data ────────────────────────────────────────────────────────────────

def _clean_justification(text: str) -> str:
    cleaned = str(text or "")
    cleaned = cleaned.replace("Heuristic fallback: ", "")
    cleaned = cleaned.replace("Fit assessment based on profile signals: ", "")
    if cleaned.lower().startswith("llm error:"):
        cleaned = ""
    marker = " LLM fallback used because"
    if marker in cleaned:
        cleaned = cleaned.split(marker, 1)[0]
    cleaned = cleaned.strip()
    if not cleaned:
        return "Fit assessment based on profile signals."
    return cleaned[0].upper() + cleaned[1:]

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
    df["Justification"] = df["Justification"].map(_clean_justification)
    feedback_adjustment = {"thumbs_up": 1, "thumbs_down": -1}
    df["Score"] = (
        df["Score"]
        + df["Feedback"].map(feedback_adjustment).fillna(0).astype(int)
    ).clip(1, 10)
    df = df.sort_values(["Score", "Last Run"], ascending=[False, False]).reset_index(drop=True)

    if CLUSTERS_PATH.exists():
        clusters = pd.read_csv(CLUSTERS_PATH)
        clusters = clusters.rename(columns={"company": "Company", "score": "Cluster Base Score"})
        clusters["Name"] = (clusters["first_name"].fillna("") + " " + clusters["last_name"].fillna("")).str.strip()
        df = df.merge(
            clusters[["Name", "Company", "cluster_id", "cluster_label"]],
            left_on=["Name", "Company"],
            right_on=["Name", "Company"],
            how="left",
        )
        df = df.rename(columns={"cluster_id": "Cluster", "cluster_label": "Cluster Label"})

    return df


df = load_data()

if df.empty:
    st.info("No scoring runs yet. Run `python -m leadgen.score_leads` to populate.")
    st.stop()

# ── KPI tiles ────────────────────────────────────────────────────────────────

col1, col2, col3, col4, col5, col6 = st.columns(6)
col1.metric("Total Leads", len(df))
col2.metric("Avg Score", f"{df['Score'].mean():.1f} / 10")
col3.metric("High-fit (≥ 7)", int((df["Score"] >= 7).sum()))
col4.metric("Needs Review (≤ 3)", int((df["Score"] <= 3).sum()))
col5.metric("Thumbs up", int((df["Feedback"] == "thumbs_up").sum()))
if "Cluster" in df.columns:
    col6.metric("Clusters", int(df["Cluster"].dropna().nunique()))
else:
    col6.metric("Clusters", 0)

st.divider()

# ── Score colour coding ───────────────────────────────────────────────────────

def _colour_score(val: int) -> str:
    if val >= 8:
        return "background-color: #d4edda; color: #155724"
    if val >= 5:
        return "background-color: #fff3cd; color: #856404"
    return "background-color: #f8d7da; color: #721c24"


def _style_score_table(frame: pd.DataFrame) -> pd.io.formats.style.Styler:
    styler = frame.style
    if hasattr(styler, "map"):
        return styler.map(_colour_score, subset=["Score"])
    return styler.applymap(_colour_score, subset=["Score"])


# ── Filters ───────────────────────────────────────────────────────────────────

with st.expander("Filters", expanded=False):
    industries = ["All"] + sorted(df["Industry"].unique().tolist())
    selected_industry = st.selectbox("Industry", industries)
    min_score = st.slider("Minimum score", 1, 10, 1)
    feedback_options = ["All", "thumbs_up", "thumbs_down", "unreviewed"]
    selected_feedback = st.selectbox("Feedback", feedback_options)
    if "Cluster Label" in df.columns:
        cluster_options = ["All"] + sorted([c for c in df["Cluster Label"].dropna().unique().tolist()])
        selected_cluster = st.selectbox("Cluster", cluster_options)
    else:
        selected_cluster = "All"

filtered = df.copy()
if selected_industry != "All":
    filtered = filtered[filtered["Industry"] == selected_industry]
filtered = filtered[filtered["Score"] >= min_score]
if selected_feedback != "All":
    if selected_feedback == "unreviewed":
        filtered = filtered[filtered["Feedback"] == ""]
    else:
        filtered = filtered[filtered["Feedback"] == selected_feedback]
if selected_cluster != "All" and "Cluster Label" in filtered.columns:
    filtered = filtered[filtered["Cluster Label"] == selected_cluster]

# ── Ranked table ──────────────────────────────────────────────────────────────

st.subheader(f"Ranked Leads ({len(filtered)} shown)")
st.dataframe(
    _style_score_table(filtered),
    use_container_width=True,
    hide_index=True,
)

reviewed = df[df["Feedback"].isin(["thumbs_up", "thumbs_down"])]
st.download_button(
    "Export reviewed leads",
    reviewed.to_csv(index=False).encode("utf-8"),
    file_name="reviewed_leads.csv",
    mime="text/csv",
    disabled=reviewed.empty,
)

if "Cluster Label" in df.columns:
    st.subheader("Cluster Insights")
    cluster_summary = (
        df.dropna(subset=["Cluster Label"])
        .groupby("Cluster Label", as_index=False)
        .agg(
            Leads=("Name", "count"),
            AvgScore=("Score", "mean"),
            ThumbsUp=("Feedback", lambda x: int((x == "thumbs_up").sum())),
        )
        .sort_values("AvgScore", ascending=False)
    )
    cluster_summary["AvgScore"] = cluster_summary["AvgScore"].round(2)
    st.dataframe(cluster_summary, use_container_width=True, hide_index=True)

# ── Score distribution ────────────────────────────────────────────────────────

st.divider()
st.subheader("Score Distribution")
dist = df["Score"].value_counts().sort_index().rename_axis("Score").reset_index(name="Count")
st.bar_chart(dist.set_index("Score"))

# ── Human feedback ────────────────────────────────────────────────────────────

st.divider()
st.subheader("Submit Human Feedback")

selected_name = st.selectbox(
    "Select a lead",
    df["Name"].tolist(),
    index=0,
)
current_feedback = df.loc[df["Name"] == selected_name, "Feedback"].iloc[0]
current_score = int(df.loc[df["Name"] == selected_name, "Score"].iloc[0])
st.caption(
    f"Current feedback for {selected_name}: {current_feedback or 'unreviewed'} | Current displayed score: {current_score}"
)
feedback_choice = st.radio(
    "Your assessment",
    ["thumbs_up", "thumbs_down"],
    format_func=lambda x: "👍 Good score" if x == "thumbs_up" else "👎 Bad score",
    horizontal=True,
)

if st.button("Submit Feedback"):
    set_feedback(selected_name, feedback_choice)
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
    if "justification" in raw.columns:
        raw["justification"] = raw["justification"].map(_clean_justification)
    st.dataframe(raw, use_container_width=True, hide_index=True)
