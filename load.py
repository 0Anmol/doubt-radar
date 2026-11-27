"""Shared loader: use the AI-tagged file if classify.py has run, else the sample labels."""
import csv
import os

RULE_ROUTE = {"Concept": "AI tutor", "Numerical": "Subject teacher", "Exam strategy": "Mentor",
              "Platform/Tech issue": "Tech support", "Content error": "Content team"}


def load_doubts():
    """Returns (rows, source) where source is 'ai' or 'sample'."""
    if os.path.exists("data/doubts_classified.csv"):
        with open("data/doubts_classified.csv", encoding="utf-8") as f:
            return [r for r in csv.DictReader(f) if r["ai_status"] == "ok"], "ai"
    with open("data/doubts_raw.csv", encoding="utf-8") as f:
        raw = list(csv.DictReader(f))
    with open("data/ground_truth.csv", encoding="utf-8") as f:
        truth = {r["doubt_id"]: r for r in csv.DictReader(f)}
    rows = []
    for r in raw:
        t = truth[r["doubt_id"]]
        rows.append({**r, **t, "difficulty": "", "route_to": RULE_ROUTE[t["doubt_type"]], "summary": "", "ai_status": "sample"})
    return rows, "sample"
