"""How accurate is the AI tagging? Compare classify.py output with the known labels.

Writes reports/eval.md. Run after classify.py.
"""
import csv
from collections import Counter

FIELDS = ["subject", "chapter", "doubt_type", "language"]

with open("data/ground_truth.csv", encoding="utf-8") as f:
    truth = {r["doubt_id"]: r for r in csv.DictReader(f)}
with open("data/doubts_classified.csv", encoding="utf-8") as f:
    ai = [r for r in csv.DictReader(f) if r["ai_status"] == "ok"]

lines = [f"# AI tagging accuracy: {ai[0].get('ai_model', 'AI')} ({len(ai)} doubts)\n", "| Field | Accuracy |", "|---|---|"]
mistakes = Counter()
for field in FIELDS:
    right = sum(r[field] == truth[r["doubt_id"]][field] for r in ai)
    lines.append(f"| {field} | {100 * right / len(ai):.1f}% |")
    for r in ai:
        if r[field] != truth[r["doubt_id"]][field]:
            mistakes[(field, truth[r["doubt_id"]][field], r[field], r["doubt_text"])] += 1

lines += ["", "## Most common mistakes", "", "| Field | Expected | AI said | Doubt | Times |", "|---|---|---|---|---|"]
for (field, exp, got, text), n in mistakes.most_common(10):
    lines.append(f"| {field} | {exp} | {got} | {text} | {n} |")

open("reports/eval.md", "w", encoding="utf-8").write("\n".join(lines))
print("\n".join(lines))
