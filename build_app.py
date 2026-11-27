"""Collect everything the web app shows into webapp/data.js (doubts, SQL results, AI accuracy)."""
import csv
import json
import os

from load import load_doubts
from run_sql import run_queries

FIELDS = ["subject", "chapter", "doubt_type", "language"]


def accuracy(path):
    """Accuracy per field + most common mistakes, for one classified file."""
    if not os.path.exists(path):
        return None
    with open("data/ground_truth.csv", encoding="utf-8") as f:
        truth = {r["doubt_id"]: r for r in csv.DictReader(f)}
    with open(path, encoding="utf-8") as f:
        ai = [r for r in csv.DictReader(f) if r["ai_status"] == "ok"]
    acc = {fld: round(100 * sum(r[fld] == truth[r["doubt_id"]][fld] for r in ai) / len(ai), 1) for fld in FIELDS}
    mistakes = {}
    for r in ai:
        for fld in FIELDS:
            exp = truth[r["doubt_id"]][fld]
            if r[fld] != exp:
                key = (fld, exp, r[fld], r["doubt_text"])
                mistakes[key] = mistakes.get(key, 0) + 1
    top = sorted(mistakes.items(), key=lambda kv: -kv[1])[:6]
    return {
        "model": ai[0].get("ai_model", "AI"),
        "accuracy": acc,
        "mistakes": [{"field": f, "expected": e, "got": g, "text": t, "count": n} for (f, e, g, t), n in top],
    }


rows, source = load_doubts()
keep = ["doubt_id", "created_at", "student_id", "batch", "channel", "doubt_text", "first_response_minutes",
        "resolved", "rating", "subject", "chapter", "doubt_type", "difficulty", "language", "route_to", "summary"]
data = {
    "source": source,
    "model": rows[0].get("ai_model") or ("sample labels" if source == "sample" else "AI"),
    "doubts": [[r.get(k, "") for k in keep] for r in rows],  # arrays, not objects: keeps the file small
    "fields": keep,
    "sql": run_queries(rows),
    "eval": {"v1": accuracy("data/doubts_classified_v1.csv"), "v2": accuracy("data/doubts_classified.csv")},
}
os.makedirs("webapp", exist_ok=True)
with open("webapp/data.js", "w", encoding="utf-8") as f:
    f.write("window.DOUBT_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n")
print(f"Wrote webapp/data.js ({len(rows)} doubts, {len(data['sql'])} SQL results, tags: {data['model']})")
