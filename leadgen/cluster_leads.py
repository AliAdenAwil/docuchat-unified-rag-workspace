"""Cluster scored leads into interpretable segments for demo storytelling."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import pandas as pd
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer


BASE_DIR = Path(__file__).parent
CONTACTS_PATH = BASE_DIR / "contacts.csv"
EVAL_DB_PATH = BASE_DIR / "eval_log.db"
CLUSTERS_CSV_PATH = BASE_DIR / "lead_clusters_latest.csv"


def _load_latest_scores(db_path: Path) -> pd.DataFrame:
    conn = sqlite3.connect(db_path)
    df = pd.read_sql_query(
        """
        SELECT
            contact_id,
            contact_name,
            company,
            industry,
            score,
            COALESCE(human_feedback, '') AS feedback,
            run_at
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


def _build_feature_text(row: pd.Series) -> str:
    score_bucket = "high" if row["score"] >= 8 else "mid" if row["score"] >= 5 else "low"
    feedback = row["feedback"] or "unreviewed"
    return " ".join(
        [
            str(row.get("industry", "")),
            str(row.get("title", "")),
            str(row.get("company_size", "")),
            f"score_{score_bucket}",
            f"feedback_{feedback}",
        ]
    ).lower()


def _cluster_label(cluster_row: pd.DataFrame) -> str:
    dominant_industry = cluster_row["industry"].mode().iloc[0]
    avg_score = cluster_row["score"].mean()
    score_tag = "High-fit" if avg_score >= 8 else "Mid-fit" if avg_score >= 5 else "Low-fit"
    return f"{score_tag} - {dominant_industry}"


def cluster_leads(max_clusters: int = 4) -> Path:
    contacts = pd.read_csv(CONTACTS_PATH)
    scores = _load_latest_scores(EVAL_DB_PATH)

    merged = contacts.merge(scores, left_on="id", right_on="contact_id", how="left")
    merged = merged.dropna(subset=["score"]).copy()
    if merged.empty:
        raise RuntimeError("No scored leads found. Run leadgen.score_leads first.")

    merged["industry"] = merged.get("industry_x", merged.get("industry", "unknown"))
    merged["company"] = merged.get("company_x", merged.get("company", "unknown"))
    merged["feedback"] = merged.get("feedback", "")

    merged["feature_text"] = merged.apply(_build_feature_text, axis=1)

    n_samples = len(merged)
    if n_samples < 2:
        merged["cluster_id"] = 0
        merged["cluster_label"] = "Single lead segment"
        merged.drop(columns=["feature_text"]).to_csv(CLUSTERS_CSV_PATH, index=False)
        return CLUSTERS_CSV_PATH

    n_clusters = max(2, min(max_clusters, n_samples))

    vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
    matrix = vectorizer.fit_transform(merged["feature_text"])

    model = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
    merged["cluster_id"] = model.fit_predict(matrix)

    labels: dict[int, str] = {}
    for cluster_id, group in merged.groupby("cluster_id"):
        labels[int(cluster_id)] = _cluster_label(group)

    merged["cluster_label"] = merged["cluster_id"].map(labels)

    columns = [
        "id",
        "first_name",
        "last_name",
        "title",
        "company_size",
        "industry",
        "company",
        "score",
        "feedback",
        "cluster_id",
        "cluster_label",
        "run_at",
    ]
    merged[columns].to_csv(CLUSTERS_CSV_PATH, index=False)
    return CLUSTERS_CSV_PATH


def main() -> None:
    parser = argparse.ArgumentParser(description="Cluster scored leads into demo segments.")
    parser.add_argument("--max-clusters", type=int, default=4, help="Maximum number of clusters")
    args = parser.parse_args()

    output = cluster_leads(max_clusters=max(2, args.max_clusters))
    print(f"Clustered leads written to: {output}")


if __name__ == "__main__":
    main()
