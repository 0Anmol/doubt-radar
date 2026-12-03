# Doubt Radar: AI triage and insights for student doubts

A small, end-to-end AI product project for an edtech doubt-solving flow (JEE/NEET prep).
Claude tags every student doubt, the data lives in Supabase (Postgres), SQL answers product
questions, and a one-page dashboard turns it into decisions.

### Ask a doubt: the AI tutor

The chat works like any chatbot: separate conversations in the sidebar (titled automatically, can be
renamed or deleted), memory of earlier messages in the same chat for follow-ups, streamed answers with
a **Stop** button, **Regenerate**, copy buttons, and Markdown with code blocks and tables.

Students ask in English or Hinglish. The AI first triages the doubt, then answers step by step in
the student's language, streamed live. Doubts it shouldn't answer alone are routed: hard ones and
answer-key disputes are flagged for a teacher, app problems raise a tech-support ticket, and content
mistakes go to the content team. Students rate each answer 👍/👎 (saved to `data/feedback.csv`).

![AI tutor chat](reports/chat.png)

### Photo doubts

Most JEE/NEET doubts are a photo of a question, not typed text. Students tap 📷, paste a screenshot or
drop an image, and can add a note like "Q14 samjhao". The photo is shrunk in the browser (≤1600px JPEG,
usually under 500 KB), then:

1. **Read** (`vision.py`): the model writes out the question exactly (options and maths included),
   picks the question the student pointed to, and describes any diagram. Blurry photos or photos
   with no question are turned away with a clear message instead of a guessed answer.
2. **Triage**: the text read from the photo goes through the normal tagger, so photo doubts show up in
   the same chapter and route analytics as typed ones.
3. **Answer**: the tutor gets both the text and the photo, so it can look at the diagram itself.

The student sees a "Read from your photo" panel and can check what the AI understood. Photos are stored
under random names in `data/uploads/` and served only to the student who sent them, or to an admin.

### Team view: analytics

![Doubt Radar web app](reports/webapp.png)

**Live triage:** type any doubt, and the AI tags it and decides who should answer:

![Live triage](reports/webapp-triage.png)

## The problem

Students post thousands of doubts a day: in the app, in live-class chat, on WhatsApp. Teachers
answer them one by one, so the team can't easily answer basic product questions:

- Which chapters are students stuck on this week?
- Which doubts wait too long, and does that hurt satisfaction?
- How much of this could an AI tutor handle safely, and what must go to a human?

## What I built

| Step | File | What it does |
|---|---|---|
| 1. Data | `generate_data.py` | 600 realistic sample doubts (English + Hinglish), with reply time, resolution and rating |
| 2. AI tagging | `classify.py` | Gemini (free tier) or Claude tags each doubt: subject, chapter, type, difficulty, language, where to route it, one-line summary. Uses structured output, so every answer is valid JSON in a fixed format |
| 3. Evaluation | `evaluate.py` | Measures the AI's accuracy per field against known labels and lists its most common mistakes |
| 4. Database | `supabase/schema.sql` | Table, indexes and a daily summary view for Supabase |
| 5. Analysis | `supabase/analysis.sql`, `run_sql.py` | 8 product questions answered in SQL; results exported as CSVs for Google Sheets |
| 6. Dashboard | `build_dashboard.py` → `dashboard.html` | One-page report: KPIs, charts, auto-written insights |
| 7. AI tutor | `tutor.py` | Answers doubts in the student's language, with route-specific behaviour (answer / flag for teacher / raise ticket) |
| 8. Web app | `app.py` + `webapp/` | **Ask-a-doubt chat** with streaming answers and feedback, plus analytics, doubt explorer, live triage, AI accuracy and SQL viewer |
| 8b. Photo doubts | `vision.py` | Reads a photo of a question into text (with the diagram described) before triage; the tutor also sees the photo |
| 9. Logins | `auth.py` | Student and admin roles, hashed passwords, sessions, saved chat history |

### Prompt and product decisions

- **Fixed categories, not free text.** The AI must pick from a closed list of chapters and types,
  so the output can be counted and charted. Free-text tags ("rotation", "rotational mech", "RM")
  would be useless for reporting.
- **Hinglish is a first-class language.** About 40% of doubts mix Hindi and English, so the
  prompt names it explicitly and the classifier detects it.
- **Routing rules live in the prompt.** Easy and medium concept doubts go to the AI tutor. Hard
  ones, or cases where a student disputes the answer key, go to a teacher. Tech issues and content
  errors go to their own teams.
- **Cost control.** Many students ask the same question word for word, so each distinct text is
  tagged once and reused. Effort is set to `low` because tagging is a simple task.
- **Triage before answering.** The tutor sees the triage tags, so it behaves differently per
  route: it teaches academic doubts, but for an app crash it gives quick fixes and raises a
  ticket instead of a lecture.
- **Follow-ups keep context.** "Simple example ke saath samjhao" is tagged using the previous
  question as context, but a new unrelated question is tagged on its own.
- **Answer quality is measured.** Every 👍/👎 is logged with the doubt's tags, so the team can see
  which chapters or doubt types the tutor handles badly.
- **Two providers, same output.** The same prompt and schema run on Gemini or Claude, so the
  models can be compared on accuracy and cost with `evaluate.py`.
- **Measured, not assumed.** `evaluate.py` checks accuracy before anyone trusts the dashboard.

## Evaluation: how good is the AI tagging?

All 600 doubts were tagged with **Gemini 3.5 Flash-Lite** (free tier), then checked against
known labels with `evaluate.py`.

| Field | Prompt v1 | Prompt v2 |
|---|---|---|
| Subject | 99.0% | **100%** |
| Chapter | 100% | **100%** |
| Language (English / Hinglish) | 100% | **100%** |
| Doubt type | 75.7% | **91.8%** |

**What went wrong in v1:** the model often called "how do I solve this" doubts *Concept*, and
read "my answer is 2/7 but the key says 4/9" as a *Content error*. The v1 prompt never said
where Concept ends and Numerical begins.

**The fix (v2):** one clear rule in the prompt: *Numerical = wants to solve something;
Concept = wants to understand why*. It also says that disputing the answer key on an attempted
problem is still Numerical, and that study-plan questions are "Not academic" even when they
name a subject.

**What's left:** most of the remaining errors are borderline doubts where a human could also
argue for either label (e.g. "Dihybrid cross ka ratio 9:3:3:1 kaise aata hai"). The next step
would be a second human labeller to measure how often people agree, before tuning further.
Full reports: `reports/eval_v1.md` and `reports/eval.md`.

With v2 tags, the AI tutor could take **71% of doubts**. The rest go to teachers, mentors,
tech support or the content team.

## Findings (sample data)

1. **Rotational Motion is 16% of all doubts**, about 2.8x the 8th-ranked chapter. A short
   revision video plus a solved-problem set for this one chapter would cut the most volume.
2. **Night doubts wait 59 min vs 37 min in the day**, and 22% of doubts arrive between 10pm and 6am.
3. **Hinglish doubts get slower replies (50 vs 36 min) and lower ratings (3.55 vs 3.89).**
4. **Speed drives satisfaction:** the average rating drops from 4.5 (reply under 30 min) to 2.3
   (over 2 hours).
5. **Content-error reports are the slowest category** (median 155 min) and only 65% get resolved.
   They sit in the teacher queue when they should go to the content team.

## Recommendations

| Priority | Action | Metric to watch |
|---|---|---|
| P0 | AI tutor for concept doubts at night, answering in the student's language (Hinglish included) | Night median first reply < 15 min; rating ≥ 4 |
| P1 | Auto-route content errors and tech issues to their own teams | Content-error resolution rate 65% → 90% |
| P1 | Rotational Motion revision pack, sent to students who asked about it | Doubts per active student in that chapter, week over week |
| P2 | Weekly "top 5 stuck chapters" report to faculty (Supabase view → Google Sheets) | Faculty uses it in planning |

**Guardrail:** for the first month, a teacher reviews 10% of AI tutor answers. Any chapter whose
answers are rated below 4 goes back to teachers.

## Run it

**Quickest way to see everything:** start the web app.

```bash
cd doubt-radar && source .venv/bin/activate
python auth.py create-admin   # once: create your admin login (password is typed privately)
python app.py                 # opens http://localhost:8000 in your browser
```

**Logins and roles**

| Role | How to get one | Can see |
|---|---|---|
| Student | "Create student account" on the login page, or an admin adds them | Only the AI tutor chat and their own past chats |
| Admin | `python auth.py create-admin`, or another admin adds them | Everything: chat, analytics, live triage, AI quality/SQL, and **Users & history** to read any user's chats |

Accounts and chats live in a local SQLite database (`data/app.db`). Passwords are hashed with
scrypt, never stored as text. Logins use a random session token in an HttpOnly, SameSite=Strict
cookie, and only a hash of the token is stored. After 5 wrong passwords an account is locked for 5
minutes. The analytics dataset is only served to admins. To stop students signing up themselves, run
with `ALLOW_SIGNUP=0 python app.py`. Other commands: `python auth.py list`, `python auth.py reset-password`.

The API key stays on the server and is never sent to the browser. Without a key the app
still works; only Live triage is turned off. Press Ctrl+C in the terminal to stop it.

**The full pipeline, step by step:**

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python generate_data.py         # sample data
python run_sql.py               # SQL analysis -> reports/
python build_dashboard.py       # open dashboard.html in a browser

# AI tagging: free Gemini key from https://aistudio.google.com/apikey
export GEMINI_API_KEY=your-key
python classify.py --limit 50   # quick trial
python classify.py              # all doubts (only 37 distinct texts -> 37 API calls)
# or with Claude: export ANTHROPIC_API_KEY=... && python classify.py --provider claude
python evaluate.py              # accuracy report -> reports/eval.md
python run_sql.py && python build_dashboard.py   # rerun on the AI tags
python app.py                   # web app (rebuilds its data on start)
```

If Gemini says the model is not found, the script lists available models; pick one with
`export GEMINI_MODEL=<name>`. Free-tier rate limits are handled with automatic retries.

Until `classify.py` has been run, the SQL and the dashboard use the sample labels. After it runs,
they switch to the AI tags automatically.

### Supabase

1. Create a free project at supabase.com and open **SQL Editor**. Run `supabase/schema.sql`.
2. In **Table Editor → doubts → Insert → Import data from CSV**, upload `data/doubts_classified.csv`.
3. Run any query from `supabase/analysis.sql` in the SQL Editor.

### Google Sheets

Import `reports/q*.csv` (File → Import), or import `data/doubts_classified.csv` and build a pivot
table with Rows = `chapter`, Columns = `doubt_type`, Values = `COUNTA(doubt_id)`.
Useful formulas:

```
=MEDIAN(FILTER(G:G, N:N="Hinglish"))           median reply time for Hinglish doubts
=COUNTIFS(K:K,"Rotational Motion", H:H,TRUE)    resolved Rotational Motion doubts
```

## Limitations

- The data is synthetic, built from 37 question templates with patterns deliberately planted
  in it. On real data, the next step is to tag a few hundred doubts by hand to build a real
  evaluation set.
- Reply time is used as a stand-in for answer quality. A production version would also track
  whether the student asked again on the same topic.

## Tools

Gemini API (google-genai) and Claude API (Anthropic SDK), both with structured JSON output · Supabase / Postgres · SQL · DuckDB (to run
the same SQL locally) · Google Sheets · Chart.js
