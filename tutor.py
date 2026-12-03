"""AI tutor: answers a student's doubt, streamed word by word.

The answer depends on how the doubt was triaged (classify.py):
  AI tutor          -> full step-by-step answer
  Subject teacher   -> answer, and the doubt is flagged for a teacher to double-check
  Mentor            -> study / exam-strategy advice
  Tech support      -> no teaching: short acknowledgement + a few quick fixes, ticket raised
  Content team      -> no teaching: thank the student, mistake reported to the content team
"""
import os
import random
import time

import vision

GEMINI_ANSWER_MODEL = os.environ.get("GEMINI_ANSWER_MODEL", os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
# Free-tier models are sometimes overloaded (503). If the main one is busy, try these next.
GEMINI_BACKUP_MODELS = [m for m in os.environ.get("GEMINI_BACKUP_MODELS", "gemini-3.1-flash-lite,gemini-3.6-flash").split(",") if m]


class TutorBusy(Exception):
    """Every model was busy or rate limited. Safe to show to the student."""
CLAUDE_MODEL = "claude-opus-5-5"

TUTOR_SYSTEM = """You are a friendly, sharp tutor for Indian JEE/NEET students inside a learning app.

How to answer:
- Reply in the student's language. If they write Hinglish (Hindi in Roman script mixed with
  English), reply in natural Hinglish. If they write English, reply in English.
- Start with the key idea in one or two sentences, then explain step by step.
- For numericals: list what is given, the formula, the steps, and the final answer with units.
- Keep it under about 250 words unless the problem truly needs more. Short paragraphs.
- Formatting: plain Markdown only (**bold**, numbered or bulleted lists, `inline code`).
  No LaTeX and no $ signs. Write maths in plain text with Unicode: v = ωR, a = g sinθ / (1 + k²/R²),
  x², √2, ∫, Δ, ≤.
- End with one short "Quick check" question so the student can test themselves.
- If the question is unclear or missing information (e.g. "Q14 of the DPP" without the
  question), say what you need and explain the general method meanwhile.
- Never make up facts. If unsure, say so.
- This is a conversation: use earlier messages for follow-ups ("aur simple samjhao", "why step 3?")
  and don't repeat a full explanation the student already has.
- Photo doubts: the student's message contains the question as read from their photo, marked
  [Photo of question], and the photo itself is attached. Trust the photo if the two disagree. If
  the student circled or marked a particular question, answer that one."""

ROUTE_GUIDE = {
    "AI tutor": "Answer the doubt fully.",
    "Subject teacher": "Answer the doubt fully, but this one is hard or disputes an answer key, so a subject "
                       "teacher will also review it. Mention that in one line at the end. If the student says the "
                       "answer key is wrong, work it out carefully and say which answer you get.",
    "Mentor": "This is a study-plan or exam-strategy question. Answer like an experienced mentor: practical, "
              "specific, encouraging. Give a short plan with numbers (hours, days, number of PYQs).",
    "Tech support": "This is an app or technical problem, not a study doubt. Do not teach. In 2-4 short lines: "
                    "acknowledge it, give 2-3 quick things to try (update app, switch network, clear cache, "
                    "re-login), and say a support ticket has been raised and the team will follow up.",
    "Content team": "The student is reporting a mistake in our content. Do not lecture. In 2-4 short lines: thank "
                    "them, briefly say whether their correction looks right if you can tell, and say it has been "
                    "sent to the content team to fix.",
}


def build_system(tags: dict) -> str:
    return (TUTOR_SYSTEM + "\n\nThis doubt was triaged as: "
            f"subject={tags['subject']}, chapter={tags['chapter']}, type={tags['doubt_type']}, "
            f"difficulty={tags['difficulty']}, language={tags['language']}, route={tags['route_to']}.\n"
            + ROUTE_GUIDE.get(tags["route_to"], ROUTE_GUIDE["AI tutor"]))


def make_gemini_tutor():
    from google import genai
    from google.genai import errors, types

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    def stream(question, history, tags, image=None):
        contents = [types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part(text=m["text"])])
                    for m in history]
        parts = [types.Part.from_bytes(data=image[0], mime_type=image[1])] if image else []
        contents.append(types.Content(role="user", parts=parts + [types.Part(text=question)]))
        config = types.GenerateContentConfig(system_instruction=build_system(tags), temperature=0.4)
        models = [GEMINI_ANSWER_MODEL] + [m for m in GEMINI_BACKUP_MODELS if m != GEMINI_ANSWER_MODEL]
        for attempt in range(6):
            model = models[attempt % len(models)]
            sent = False
            try:
                for chunk in client.models.generate_content_stream(model=model, contents=contents, config=config):
                    if chunk.text:
                        sent = True
                        yield chunk.text
                return
            except errors.APIError as e:
                busy = e.code == 429 or (e.code and e.code >= 500)
                if sent or not (busy or e.code == 404):  # never restart an answer that is half shown
                    raise
                time.sleep(min(8, 1.5 * (attempt + 1)) + random.random())  # ~25 s worst case in total
        raise TutorBusy("The AI tutor is very busy right now (free tier). Please try again in a minute.")

    return stream, GEMINI_ANSWER_MODEL


def make_claude_tutor():
    import anthropic

    client = anthropic.Anthropic()

    def stream(question, history, tags, image=None):
        messages = [{"role": "user" if m["role"] == "user" else "assistant", "content": m["text"]} for m in history]
        content = [vision.claude_image_block(*image), {"type": "text", "text": question}] if image else question
        messages.append({"role": "user", "content": content})
        with client.beta.messages.stream(
            model=CLAUDE_MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium"},
            system=build_system(tags),
            messages=messages,
        ) as s:
            for event in s:
                if event.type == "content_block_delta" and event.delta.type == "text_delta":
                    yield event.delta.text

    return stream, CLAUDE_MODEL
