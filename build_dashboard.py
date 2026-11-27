"""Build dashboard.html: a single-file dashboard (open it in any browser, no server needed)."""
import json
import statistics as st
from collections import Counter, defaultdict
from datetime import datetime

from load import load_doubts

rows, source = load_doubts()
for r in rows:
    r["mins"] = int(r["first_response_minutes"])
    r["hour"] = datetime.strptime(r["created_at"], "%Y-%m-%d %H:%M").hour
    r["night"] = r["hour"] >= 22 or r["hour"] < 6
    r["rating_n"] = int(r["rating"]) if r["rating"] else None


def median(xs):
    return round(st.median(xs)) if xs else 0


def avg_rating(rs):
    xs = [r["rating_n"] for r in rs if r["rating_n"]]
    return round(sum(xs) / len(xs), 2) if xs else 0


def bucket(m):
    return "< 30 min" if m < 30 else "30–60 min" if m < 60 else "1–2 hrs" if m < 120 else "> 2 hrs"


def group(keyfn):
    g = defaultdict(list)
    for r in rows:
        g[keyfn(r)].append(r)
    return g


chapters = Counter(r["chapter"] for r in rows if r["subject"] != "Not academic").most_common(8)
types = sorted(group(lambda r: r["doubt_type"]).items(), key=lambda kv: -median([r["mins"] for r in kv[1]]))
hours = Counter(r["hour"] for r in rows)
by_bucket = group(lambda r: bucket(r["mins"]))
langs = group(lambda r: r["language"])
routes = Counter(r["route_to"] for r in rows)
night = [r for r in rows if r["night"]]
day = [r for r in rows if not r["night"]]

kpis = {
    "Doubts": len(rows),
    "Resolved": f"{100 * sum(r['resolved'] == 'true' for r in rows) / len(rows):.0f}%",
    "Median first reply": f"{median([r['mins'] for r in rows])} min",
    "Avg rating": f"{avg_rating(rows)} / 5",
    "AI tutor can take": f"{100 * routes['AI tutor'] / len(rows):.0f}%",
}

top_ch, top_n = chapters[0]
slow_type, slow_rows = types[0]
insights = [
    f"<b>{top_ch}</b> alone is {100 * top_n / len(rows):.0f}% of all doubts, about {top_n / chapters[-1][1]:.1f}x the 8th chapter. A short revision video plus a solved-problem set here would cut the most volume.",
    f"Night doubts (10pm–6am) wait <b>{median([r['mins'] for r in night])} min</b> vs {median([r['mins'] for r in day])} min in the day, and {100 * len(night) / len(rows):.0f}% of doubts come in at night. An AI tutor for the night shift is the clearest win.",
    f"Hinglish doubts are {100 * len(langs['Hinglish']) / len(rows):.0f}% of volume but get slower replies ({median([r['mins'] for r in langs['Hinglish']])} vs {median([r['mins'] for r in langs['English']])} min) and lower ratings ({avg_rating(langs['Hinglish'])} vs {avg_rating(langs['English'])}). The AI tutor must answer in Hinglish.",
    f"Ratings fall from <b>{avg_rating(by_bucket['< 30 min'])}</b> (reply under 30 min) to <b>{avg_rating(by_bucket['> 2 hrs'])}</b> (over 2 hrs). Speed is the main driver of satisfaction.",
    f"<b>{slow_type}</b> reports are the slowest (median {median([r['mins'] for r in slow_rows])} min) and only {100 * sum(r['resolved'] == 'true' for r in slow_rows) / len(slow_rows):.0f}% get resolved. These need their own queue, not the teacher queue.",
]

# Latest doubts for the table, one row per distinct question
seen, recent = set(), []
for r in reversed(rows):
    if r["doubt_text"] not in seen and len(recent) < 12:
        seen.add(r["doubt_text"])
        recent.append({k: r[k] for k in ("created_at", "doubt_text", "subject", "chapter", "doubt_type", "language", "route_to")})

data = {
    "source": source,
    "model": rows[0].get("ai_model") or "AI",
    "kpis": kpis,
    "insights": insights,
    "chapters": chapters,
    "types": [[t, median([r["mins"] for r in rs]), len(rs)] for t, rs in types],
    "hours": [hours.get(h, 0) for h in range(24)],
    "buckets": [[b, avg_rating(by_bucket[b])] for b in ["< 30 min", "30–60 min", "1–2 hrs", "> 2 hrs"]],
    "routes": routes.most_common(),
    "recent": recent,
}

html = open("dashboard_template.html", encoding="utf-8").read().replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
open("dashboard.html", "w", encoding="utf-8").write(html)
print(f"Wrote dashboard.html ({'AI tags' if source == 'ai' else 'sample labels'}, {len(rows)} doubts)")
