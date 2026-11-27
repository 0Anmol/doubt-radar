"""Tag every student doubt with AI: subject, chapter, type, difficulty, language, routing.

Works with two providers:
  Gemini (free tier):  export GEMINI_API_KEY=...      key from https://aistudio.google.com
  Claude (paid):       export ANTHROPIC_API_KEY=...   key from https://console.anthropic.com

Usage:
  python classify.py                     # uses whichever key is set (Gemini first)
  python classify.py --provider claude   # pick one explicitly
  python classify.py --limit 50          # quick trial run

Reads data/doubts_raw.csv, writes data/doubts_classified.csv.
"""
import argparse
import csv
import os
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

CLAUDE_MODEL = "claude-opus-5-5"
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

Chapter = Literal[
    "Rotational Motion", "Electrostatics", "Kinematics", "Current Electricity",
    "Chemical Bonding", "Organic - GOC", "Mole Concept", "Chemical Equilibrium",
    "Calculus - Limits", "Calculus - Integration", "Probability", "Complex Numbers",
    "Genetics", "Human Physiology", "Cell Biology", "Other",
]


class DoubtTags(BaseModel):
    subject: Literal["Physics", "Chemistry", "Maths", "Biology", "Not academic"]
    chapter: Chapter
    doubt_type: Literal["Concept", "Numerical", "Exam strategy", "Platform/Tech issue", "Content error"]
    difficulty: Literal["Easy", "Medium", "Hard"]
    language: Literal["English", "Hinglish"]
    route_to: Literal["AI tutor", "Subject teacher", "Mentor", "Tech support", "Content team"]
    summary: str = Field(description="Under 12 words, in English")


SYSTEM = """You triage doubts that JEE/NEET students post in a learning app.
Tag each doubt so the team can route it and spot trends.

- subject: "Not academic" for study plans, mocks, app issues and content reports, even if the
  doubt names a subject (e.g. "how many hours should I give to Biology" is Not academic).
- chapter: pick the closest from the list; use "Other" for anything not academic.
- doubt_type (prompt v2: the line between Concept and Numerical is "solve" vs "understand"):
  "Numerical" = the student wants a method, calculation, derivation or step to SOLVE something:
    evaluating a limit or integral, finding a value, a ratio, when to use a formula or property
    while solving, or getting a different answer from the key on a problem they attempted
    (that is still Numerical, not Content error).
  "Concept" = the student wants to UNDERSTAND why something is true or what an idea means,
    with no calculation asked for. Notes disagreeing with NCERT is a Concept doubt.
  "Exam strategy" = study plans, mocks, time management.
  "Platform/Tech issue" = app, video, test or download problems.
  "Content error" = the student states that our lecture, notes or answer key contains a mistake
    and asks us to fix it, without asking for help solving.
- language: "Hinglish" if the doubt mixes Hindi words written in Roman script, else "English".
- route_to: "AI tutor" for common Easy/Medium concept or numerical doubts; "Subject teacher"
  for Hard ones or when the student says the answer key disagrees with them on a problem they
  attempted; "Mentor" for exam strategy; "Tech support" for platform issues; "Content team" for
  content errors.
- In a chat you may see "[Previous question, context only: ...]" followed by "New message to tag".
  Tag ONLY the new message, including its language. Use the previous question only when the new
  message is a follow-up that does not stand on its own (e.g. "simple example ke saath samjhao")."""


# ---------- Gemini ----------
def make_gemini():
    from google import genai
    from google.genai import errors, types

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM,
        response_mime_type="application/json",
        response_json_schema=DoubtTags.model_json_schema(),
        temperature=0,
    )

    def tag(text: str) -> DoubtTags:
        for attempt in range(6):
            try:
                resp = client.models.generate_content(model=GEMINI_MODEL, contents=text, config=config)
                return DoubtTags.model_validate_json(resp.text)
            except errors.APIError as e:
                if e.code == 429 or (e.code and e.code >= 500):  # free-tier rate limit / busy: wait, retry
                    wait = min(60, 5 * 2 ** attempt) + random.random()
                    print(f"  {'rate limited' if e.code == 429 else 'server busy'} ({e.code}), retrying in {wait:.0f}s...")
                    time.sleep(wait)
                    continue
                if e.code in (400, 401, 403) and "key" in str(e).lower():
                    sys.exit(f"Gemini rejected the API key: {e.message}\nCheck GEMINI_API_KEY (https://aistudio.google.com/apikey).")
                if e.code == 404:
                    names = [m.name.removeprefix("models/") for m in client.models.list() if "flash" in m.name]
                    sys.exit(f"Model '{GEMINI_MODEL}' not found. Try one of these with "
                             f"GEMINI_MODEL=<name>:\n  " + "\n  ".join(names))
                raise
        raise RuntimeError("still rate limited after 6 retries")

    return tag, GEMINI_MODEL


# ---------- Claude ----------
def make_claude():
    import anthropic

    client = anthropic.Anthropic()

    def tag(text: str) -> DoubtTags:
        resp = client.beta.messages.parse(
            model=CLAUDE_MODEL,
            max_tokens=2000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # if a request is ever declined, the API retries it on a fallback model
            output_config={"effort": "low"},  # simple classification: low effort is enough and cheaper
            system=SYSTEM,
            messages=[{"role": "user", "content": text}],
            output_format=DoubtTags,
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            raise RuntimeError(f"no tags ({resp.stop_reason})")
        return resp.parsed_output

    return tag, CLAUDE_MODEL


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["gemini", "claude"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=None, help="parallel requests (default: 2 Gemini, 8 Claude)")
    args = ap.parse_args()

    provider = args.provider or ("gemini" if os.environ.get("GEMINI_API_KEY") else
                                 "claude" if os.environ.get("ANTHROPIC_API_KEY") else None)
    if provider is None:
        sys.exit("No API key found. Get a free one at https://aistudio.google.com, then:\n"
                 "  export GEMINI_API_KEY=your-key")
    tag, model = make_gemini() if provider == "gemini" else make_claude()
    workers = args.workers or (2 if provider == "gemini" else 8)

    with open("data/doubts_raw.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))[: args.limit]

    # Many students ask the exact same question. Tag each distinct text once and reuse it:
    # same answer, a fraction of the API calls.
    texts = list(dict.fromkeys(r["doubt_text"] for r in rows))
    print(f"Tagging {len(rows)} doubts ({len(texts)} distinct) with {provider} / {model}...")

    done = [0]
    lock = threading.Lock()

    def safe_tag(text):
        try:
            result = tag(text).model_dump() | {"ai_status": "ok"}
        except (RuntimeError, ValidationError, ValueError) as e:
            print(f"  ! failed: {text[:50]}... ({e})")
            result = {"ai_status": "failed"}
        with lock:
            done[0] += 1
            print(f"  [{done[0]}/{len(texts)}] {result.get('chapter', 'failed')} | {result.get('doubt_type', '')}")
        return text, result

    with ThreadPoolExecutor(workers) as pool:
        tagged = dict(pool.map(safe_tag, texts))

    tag_fields = list(DoubtTags.model_fields) + ["ai_status", "ai_model"]
    out = [{**r, **tagged[r["doubt_text"]], "ai_model": model} for r in rows]
    with open("data/doubts_classified.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) + tag_fields, restval="")
        w.writeheader()
        w.writerows(out)
    ok = sum(r["ai_status"] == "ok" for r in out)
    print(f"Done: {ok}/{len(out)} tagged -> data/doubts_classified.csv")


if __name__ == "__main__":
    main()
