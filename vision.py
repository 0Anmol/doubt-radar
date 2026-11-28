"""Photo doubts: read a photo of a question (textbook, DPP, handwritten notes) into text.

Most JEE/NEET doubts are a photo of a question, not typed text. We read the photo once, up front:
  1. The reader writes out the question exactly (text, options, maths) and describes any diagram.
  2. That text goes through the normal triage (classify.py), so photo doubts are tagged, counted
     and charted like typed ones, and stay searchable in chat history.
  3. The tutor gets the photo itself as well, so it can look at the diagram while answering.

Images are checked here (type by magic bytes, size) before any model sees them.
"""
import base64
import binascii
import os
import random
import time

from pydantic import BaseModel, Field

MAX_IMAGE_BYTES = 4 * 1024 * 1024  # the browser shrinks photos to ~1600px JPEG first, so real ones are far smaller
MAGIC = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n", "image/webp": b"RIFF"}
CLAUDE_MODEL = "claude-opus-5-5"
GEMINI_MODEL = os.environ.get("GEMINI_VISION_MODEL", os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))


class BadImage(ValueError):
    """Safe to show to the student."""


class PhotoRead(BaseModel):
    readable: bool = Field(description="False if the photo is too blurry/dark/cut off to read, or has no question in it")
    question_text: str = Field(description="The question written out exactly as in the photo, including options. "
                                           "Maths in plain Unicode (x², √, θ, ∫), no LaTeX. Empty if not readable.")
    diagram: str = Field(description="One or two sentences describing any figure/graph/circuit and its labels; empty if none")
    problem: str = Field(description="If not readable, a short, friendly reason in English (e.g. 'The photo is blurry'); else empty")


READER_SYSTEM = """You read photos of questions that JEE/NEET students send to a doubt-solving app.
The photo may be a printed book or test page, a screenshot, or handwriting, sometimes tilted or with
several questions on it.

- Write out the question exactly as it appears, including all options (A)-(D) and given values.
  Do NOT solve it.
- If there are several questions and the student's note says which one (e.g. "Q14"), copy only that
  one. Otherwise copy the most prominent / circled / highlighted one.
- Write maths in plain text with Unicode: x², √2, θ, ω, ∫, Δ, ≤, a/b. No LaTeX, no $ signs.
- Describe any diagram briefly with its labels and values, since the triage step cannot see it.
- If the photo is unreadable or contains no question, set readable=false and say why in one short line."""


def decode_image(obj) -> tuple[bytes, str]:
    """Validate {"mime": ..., "data": base64} from the browser. Returns (bytes, mime)."""
    if not isinstance(obj, dict):
        raise BadImage("Send the photo as {mime, data}.")
    mime = str(obj.get("mime", ""))
    if mime not in MAGIC:
        raise BadImage("Please send a JPG, PNG or WebP photo.")
    try:
        data = base64.b64decode(str(obj.get("data", "")), validate=True)
    except (binascii.Error, ValueError):
        raise BadImage("The photo could not be read. Please try again.")
    if not data:
        raise BadImage("The photo is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise BadImage("That photo is too large. Please send one under 4 MB.")
    if not data.startswith(MAGIC[mime]) or (mime == "image/webp" and data[8:12] != b"WEBP"):
        raise BadImage("That file doesn't look like a real image.")
    return data, mime


def reader_prompt(note: str) -> str:
    return f"Student's note with the photo: {note}" if note else "The student sent only the photo, no note."


def photo_doubt_text(note: str, read: PhotoRead) -> str:
    """The text version of a photo doubt: used for triage, history context and storage."""
    parts = [note] if note else []
    parts.append(f"[Photo of question] {read.question_text}")
    if read.diagram:
        parts.append(f"[Diagram] {read.diagram}")
    return "\n".join(parts)


# ---------- Gemini ----------
def make_gemini_reader():
    from google import genai
    from google.genai import errors, types

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    config = types.GenerateContentConfig(
        system_instruction=READER_SYSTEM,
        response_mime_type="application/json",
        response_json_schema=PhotoRead.model_json_schema(),
        temperature=0,
    )

    def read(image: bytes, mime: str, note: str) -> PhotoRead:
        contents = [types.Part.from_bytes(data=image, mime_type=mime), reader_prompt(note)]
        for attempt in range(4):
            try:
                resp = client.models.generate_content(model=GEMINI_MODEL, contents=contents, config=config)
                return PhotoRead.model_validate_json(resp.text)
            except errors.APIError as e:
                if e.code == 429 or (e.code and e.code >= 500):
                    time.sleep(min(8, 2 * (attempt + 1)) + random.random())
                    continue
                raise
        raise RuntimeError("503 photo reader busy")

    return read


def gemini_image_part(image: bytes, mime: str):
    from google.genai import types
    return types.Part.from_bytes(data=image, mime_type=mime)


# ---------- Claude ----------
def claude_image_block(image: bytes, mime: str) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": mime,
                                        "data": base64.standard_b64encode(image).decode()}}


def make_claude_reader():
    import anthropic

    client = anthropic.Anthropic()

    def read(image: bytes, mime: str, note: str) -> PhotoRead:
        resp = client.beta.messages.parse(
            model=CLAUDE_MODEL,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low"},  # transcription, not reasoning
            system=READER_SYSTEM,
            messages=[{"role": "user", "content": [claude_image_block(image, mime),
                                                   {"type": "text", "text": reader_prompt(note)}]}],
            output_format=PhotoRead,
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            raise RuntimeError(f"photo not read ({resp.stop_reason})")
        return resp.parsed_output

    return read
