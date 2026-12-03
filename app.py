"""Doubt Radar web app: AI tutor chat for students, analytics and user histories for admins.

  python auth.py create-admin   # once: create the first admin account
  python app.py                 # opens http://localhost:8000

Who can see what
  not logged in   login page only
  student         AI tutor chat + their own chat history
  admin           everything: chat, analytics, live triage, AI quality/SQL, every user's history

Endpoints (JSON unless noted)
  POST /api/login {username, password}       POST /api/signup {username, password}   POST /api/logout
  GET  /api/me                                -> current user + whether the AI is available
  GET  /api/conversations                     -> your conversations, newest first
  GET  /api/conversation?id=N                 -> one of your conversations with all its turns
  POST /api/conversations/rename {id, title}  POST /api/conversations/delete {id}
  POST /api/ask {question, conversation_id?, image?, regenerate?}
       -> Server-Sent Events: conversation, [photo], tags, status..., delta..., done (turn saved)
          No conversation_id starts a new conversation (titled from the triage summary).
          image = {mime, data: base64}; question is optional with a photo.
          regenerate = true answers the conversation's last question again and replaces that answer.
          Closing the connection stops the answer; what was written so far is kept.
  GET  /api/image?chat_id=N                   -> the photo of one of your chats (admins: any chat)
  POST /api/feedback {chat_id, rating}        -> 👍/👎 on one of your answers
  admin only:
  POST /api/tag {text}                        GET /api/admin/users        POST /api/admin/users {username, password, role}
  GET  /api/admin/chats?user_id=N

The AI key stays on this server; the browser never sees it. Sessions are random tokens in an
HttpOnly, SameSite=Strict cookie; only a hash of each token is stored.
"""
import csv
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from functools import partial
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import auth
import classify
import tutor
import vision

PORT = int(os.environ.get("PORT", 8000))
ROOT = os.path.dirname(os.path.abspath(__file__))
FEEDBACK_CSV = os.path.join(ROOT, "data", "feedback.csv")
ON_RENDER = bool(os.environ.get("RENDER"))  # Render sets this automatically
HOST = os.environ.get("HOST", "0.0.0.0" if ON_RENDER else "127.0.0.1")
# Online, strangers could use up the free AI quota, so self sign-up is off by default there
ALLOW_SIGNUP = os.environ.get("ALLOW_SIGNUP", "0" if ON_RENDER else "1") != "0"
MAX_PER_HOUR = int(os.environ.get("MAX_QUESTIONS_PER_HOUR", 30))  # per user, protects the API quota
_recent = {}  # user_id -> timestamps of recent questions
_recent_lock = threading.Lock()


def over_limit(user_id) -> bool:
    now = time.time()
    with _recent_lock:
        times = [t for t in _recent.get(user_id, []) if now - t < 3600]
        if len(times) >= MAX_PER_HOUR:
            _recent[user_id] = times
            return True
        _recent[user_id] = times + [now]
        return False


def ensure_accounts_from_env():
    """Create accounts from environment variables on start-up (Render's disk resets on restart)."""
    for prefix, role in (("ADMIN", "admin"), ("DEMO_STUDENT", "student")):
        name, pw = os.environ.get(f"{prefix}_USERNAME", "").strip(), os.environ.get(f"{prefix}_PASSWORD", "")
        if not (name and pw):
            continue
        try:
            auth.create_user(name, pw, role)
            print(f"Created {role} account '{name}' from {prefix}_USERNAME / {prefix}_PASSWORD")
        except auth.AuthError as e:
            if "taken" in str(e):
                auth.set_password(name, pw)  # keep the password in sync with the setting
            else:
                print(f"Could not create {role} '{name}': {e}")
COOKIE = "dr_session"
feedback_lock = threading.Lock()

PUBLIC_FILES = {"/login.html", "/login.js", "/styles.css"}
ADMIN_FILES = {"/data.js"}  # the analytics dataset

provider = "gemini" if os.environ.get("GEMINI_API_KEY") else "claude" if os.environ.get("ANTHROPIC_API_KEY") else None
if provider == "gemini":
    tag_fn, model = classify.make_gemini()
    answer_fn, answer_model = tutor.make_gemini_tutor()
    read_fn = vision.make_gemini_reader()
elif provider == "claude":
    tag_fn, model = classify.make_claude()
    answer_fn, answer_model = tutor.make_claude_tutor()
    read_fn = vision.make_claude_reader()
else:
    tag_fn = model = answer_fn = answer_model = read_fn = None


CONTEXT_TURNS = 10  # earlier turns of the conversation the model sees: enough for follow-ups, still fast


class Handler(SimpleHTTPRequestHandler):
    # ---------- plumbing ----------
    def log_message(self, fmt, *args):  # keep the terminal quiet except for API calls
        if self.path.startswith("/api/"):
            super().log_message(fmt, *args)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        if self.path.startswith("/api/") or self.path.split("?")[0] in ADMIN_FILES:
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, status, payload, cookie=None):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, to):
        self.send_response(302)
        self.send_header("Location", to)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def read_json(self):
        if "application/json" not in self.headers.get("Content-Type", ""):
            raise ValueError("JSON required")  # also blocks plain HTML form posts from other sites
        length = int(self.headers.get("Content-Length", 0))
        limit = 6_000_000 if urlparse(self.path).path == "/api/ask" else 100_000  # room for one photo
        if length > limit:
            raise ValueError("too large")
        data = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data

    def sse(self, event, data):
        self.wfile.write(f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
        self.wfile.flush()

    def token(self):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return c[COOKIE].value if COOKIE in c else ""

    def user(self):
        if not hasattr(self, "_user"):
            self._user = auth.user_for_token(self.token())
        return self._user

    def cookie(self, value, max_age):
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""  # HTTPS-only online
        return f"{COOKIE}={value}; HttpOnly; SameSite=Strict; Path=/; Max-Age={max_age}{secure}"

    def same_origin(self):
        origin = self.headers.get("Origin")
        return not origin or urlparse(origin).netloc == self.headers.get("Host")

    # ---------- GET ----------
    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        user = self.user()

        if path == "/api/config":  # public: lets the login page know whether sign-up is open
            return self.send_json(200, {"signup": ALLOW_SIGNUP})
        if path.startswith("/api/"):
            if not user:
                return self.send_json(401, {"error": "Please log in."})
            if path == "/api/me":
                return self.send_json(200, {"user": user, "ai": {"live": bool(tag_fn), "photos": bool(read_fn), "model": model, "answer_model": answer_model}})
            if path == "/api/conversations":
                return self.send_json(200, {"conversations": auth.conversations_for(user["id"])})
            if path == "/api/conversation":
                try:
                    cid = int(parse_qs(url.query).get("id", [""])[0])
                except ValueError:
                    return self.send_json(400, {"error": "id must be a number"})
                conv = auth.get_conversation(user["id"], cid)
                return self.send_json(200, conv) if conv else self.send_json(404, {"error": "Conversation not found."})
            if path == "/api/image":
                return self.send_image(url, user)
            if user["role"] != "admin":
                return self.send_json(403, {"error": "Admins only."})
            if path == "/api/admin/users":
                return self.send_json(200, {"users": auth.users_overview()})
            if path == "/api/admin/chats":
                try:
                    uid = int(parse_qs(url.query).get("user_id", [""])[0])
                except ValueError:
                    return self.send_json(400, {"error": "user_id must be a number"})
                return self.send_json(200, {"chats": auth.chats_for(uid, limit=500)})
            return self.send_json(404, {"error": "not found"})

        if path in ("/", ""):
            path = self.path = "/index.html"
        if path == "/login.html" and user:
            return self.redirect("/")
        if path not in PUBLIC_FILES:
            if not user:
                return self.redirect("/login.html") if path == "/index.html" else self.send_error(401)
            if path in ADMIN_FILES and user["role"] != "admin":
                return self.send_error(403)
        return super().do_GET()

    def send_image(self, url, user):
        try:
            chat_id = int(parse_qs(url.query).get("chat_id", [""])[0])
        except ValueError:
            return self.send_json(400, {"error": "chat_id must be a number"})
        found = auth.chat_image(chat_id, None if user["role"] == "admin" else user["id"])
        if not found:
            return self.send_json(404, {"error": "No photo for this chat."})
        path, mime = found
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", "default-src 'none'")
        self.end_headers()
        self.wfile.write(data)

    def list_directory(self, path):  # never show folder listings
        self.send_error(404)

    # ---------- POST ----------
    def do_POST(self):
        if not self.same_origin():
            return self.send_json(403, {"error": "Cross-site request blocked."})
        try:
            body = self.read_json()
        except (ValueError, UnicodeDecodeError):
            return self.send_json(400, {"error": "Send a JSON object."})
        path = urlparse(self.path).path

        if path in ("/api/login", "/api/signup"):
            return self.login_or_signup(path, body)
        if path == "/api/logout":
            auth.logout(self.token())
            return self.send_json(200, {"ok": True}, cookie=self.cookie("", 0))

        user = self.user()
        if not user:
            return self.send_json(401, {"error": "Please log in."})
        if path == "/api/feedback":
            return self.feedback(user, body)
        if path in ("/api/conversations/rename", "/api/conversations/delete"):
            cid = body.get("id")
            if not isinstance(cid, int):
                return self.send_json(400, {"error": "Send the conversation id."})
            ok = (auth.rename_conversation(user["id"], cid, str(body.get("title", ""))) if path.endswith("rename")
                  else auth.delete_conversation(user["id"], cid))
            return self.send_json(200, {"ok": True}) if ok else self.send_json(404, {"error": "Conversation not found."})
        if path == "/api/admin/users":
            if user["role"] != "admin":
                return self.send_json(403, {"error": "Admins only."})
            try:
                auth.create_user(str(body.get("username", "")).strip(), str(body.get("password", "")), str(body.get("role", "student")))
            except auth.AuthError as e:
                return self.send_json(400, {"error": str(e)})
            return self.send_json(200, {"ok": True})
        if path not in ("/api/tag", "/api/ask"):
            return self.send_json(404, {"error": "not found"})
        if path == "/api/tag" and user["role"] != "admin":
            return self.send_json(403, {"error": "Admins only."})
        if not tag_fn:
            return self.send_json(503, {"error": "No API key set on the server. Set GEMINI_API_KEY and restart app.py."})
        if path == "/api/ask":
            return self.start_ask(user, body)
        text = str(body.get("text") or "").strip()
        if not 3 <= len(text) <= 1000:
            return self.send_json(400, {"error": "Write a doubt between 3 and 1000 characters."})
        return self.tag(text)

    def start_ask(self, user, body):
        """Check an /api/ask request, then stream the answer."""
        conv = None
        cid = body.get("conversation_id")
        if cid is not None:
            conv = auth.get_conversation(user["id"], cid) if isinstance(cid, int) else None
            if not conv:
                return self.send_json(404, {"error": "Conversation not found. Start a new chat."})
        regen = None
        if body.get("regenerate"):
            regen = auth.last_chat(user["id"], cid) if conv else None
            if not regen:
                return self.send_json(400, {"error": "Nothing to regenerate."})
        text = str(body.get("question") or "").strip()
        image = None
        if body.get("image") is not None:
            try:
                image = vision.decode_image(body["image"])
            except vision.BadImage as e:
                return self.send_json(400, {"error": str(e)})
        if image and len(text) > 1000:
            return self.send_json(400, {"error": "Keep the note with your photo under 1000 characters."})
        if not regen and not image and not 3 <= len(text) <= 1000:
            return self.send_json(400, {"error": "Write a doubt between 3 and 1000 characters."})
        if over_limit(user["id"]):
            return self.send_json(429, {"error": f"You've asked {MAX_PER_HOUR} questions this hour. Please take a short break and try again later."})
        return self.ask(user, text, conv, image, regen)

    def login_or_signup(self, path, body):
        username = str(body.get("username", "")).strip()
        password = str(body.get("password", ""))
        try:
            if path == "/api/signup":
                if not ALLOW_SIGNUP:
                    return self.send_json(403, {"error": "Sign-up is turned off. Ask an admin for an account."})
                auth.create_user(username, password, "student")
            token, user = auth.login(username, password)
        except auth.AuthError as e:
            return self.send_json(400, {"error": str(e)})
        return self.send_json(200, {"user": user}, cookie=self.cookie(token, auth.SESSION_DAYS * 86400))

    def tag(self, text):
        start = time.time()
        try:
            tags = tag_fn(text).model_dump()
        except BaseException as e:  # includes SystemExit from classify's helpful error messages
            return self.send_json(502, {"error": f"AI request failed: {e}"})
        return self.send_json(200, {"tags": tags, "model": model, "seconds": round(time.time() - start, 1)})

    def ask(self, user, question, conv, image=None, regen=None):
        """Stream one turn: conversation, [what we read from the photo], the triage tags, status updates,
        the answer in small pieces, then 'done'. The turn is saved, even if the student stops it early.
        A photo doubt is turned into text first, so triage, memory and analytics treat it like a typed one."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.end_headers()
        start = time.time()
        answer, tags, saved = "", None, False

        def save():
            nonlocal saved
            if saved or not answer.strip() or tags is None:
                return None
            saved = True
            seconds = round(time.time() - start, 1)
            if regen:
                auth.replace_answer(regen["id"], answer, answer_model, seconds)
                return regen["id"], seconds
            stored = auth.save_image(*image) if image else None
            return auth.save_chat(user["id"], conv["id"], question, answer, tags, answer_model, seconds, stored), seconds

        try:
            if conv:
                self.sse("conversation", {"id": conv["id"], "title": conv["title"], "new": False})
            if regen:
                question, tags = regen["question"], regen["tags"]
                history = auth.conversation_turns(conv["id"], before_id=regen["id"], limit=CONTEXT_TURNS)
                self.sse("tags", tags)
            else:
                history = auth.conversation_turns(conv["id"], limit=CONTEXT_TURNS) if conv else []
                if image:
                    read = read_fn(image[0], image[1], question)
                    if not read.readable or not read.question_text.strip():
                        why = (read.problem or "I couldn't find a question in it").strip().rstrip(".")
                        return self.sse("error", {"error": f"I couldn't read your photo: {why}. Please send a clearer, "
                                                           "well-lit photo of just the question, or type it out.", "retry": False})
                    question = vision.photo_doubt_text(question, read)
                    self.sse("photo", {"question_text": read.question_text, "diagram": read.diagram, "doubt_text": question})
                # Follow-ups like "aur simple samjhao" make no sense alone, so the tagger also sees the
                # previous question, clearly marked as context. It tags only the NEW message.
                prev = history[-2]["text"] if len(history) >= 2 else ""
                to_tag = f"[Previous question, context only: {prev[:500]}]\nNew message to tag: {question}" if prev else question
                tags = tag_fn(to_tag).model_dump()
                if conv is None:  # a new chat: named after the triage summary, like other chatbots do
                    conv = auth.create_conversation(user["id"], tags.get("summary") or question)
                    self.sse("conversation", {"id": conv["id"], "title": conv["title"], "new": True})
                self.sse("tags", tags)
            for piece in answer_fn(question, history, tags, image):
                answer += piece
                self.sse("delta", {"text": piece})
            chat_id, seconds = save() or (None, 0)
            self.sse("done", {"seconds": seconds, "model": answer_model, "chat_id": chat_id,
                              "conversation_id": conv and conv["id"], "title": conv and conv["title"]})
        except (BrokenPipeError, ConnectionResetError):
            save()  # the student pressed Stop or closed the tab: keep what was written so far
        except BaseException as e:
            msg = str(e)
            if isinstance(e, tutor.TutorBusy) or "503" in msg or "429" in msg or "UNAVAILABLE" in msg:
                msg = "The AI tutor is very busy right now (free tier). Please try again in a minute."
            else:
                msg = "Something went wrong while answering. Please try again."
                print(f"  ask error: {e}", flush=True)  # full detail stays in the terminal
            try:
                result = save()  # a half-written answer is still worth keeping
                self.sse("error", {"error": msg, "chat_id": result and result[0],
                                   "conversation_id": conv and conv["id"], "title": conv and conv["title"]})
            except (BrokenPipeError, ConnectionResetError):
                pass

    def feedback(self, user, body):
        rating = body.get("rating")
        if rating not in ("up", "down") or not isinstance(body.get("chat_id"), int):
            return self.send_json(400, {"error": "Send chat_id and rating 'up' or 'down'."})
        if not auth.rate_chat(user["id"], body["chat_id"], rating):
            return self.send_json(404, {"error": "Chat not found."})
        chat = next((c for c in auth.chats_for(user["id"], 500) if c["id"] == body["chat_id"]), None)
        if chat:  # also append to a CSV, easy to open in Google Sheets
            row = {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "user": user["username"], "rating": rating,
                   "question": chat["question"][:1000], "answer": chat["answer"][:4000],
                   **{k: str(chat["tags"].get(k, "")) for k in ("subject", "chapter", "doubt_type", "difficulty", "language", "route_to")},
                   "model": chat["model"] or ""}
            with feedback_lock:
                new = not os.path.exists(FEEDBACK_CSV)
                with open(FEEDBACK_CSV, "a", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=list(row))
                    if new:
                        w.writeheader()
                    w.writerow(row)
        return self.send_json(200, {"ok": True})


if __name__ == "__main__":
    # Rebuild the app data on every start so it always shows the latest classify.py results
    subprocess.run([sys.executable, "build_app.py"], cwd=ROOT, check=True)
    ensure_accounts_from_env()
    if not auth.has_admin():
        print("\n  No admin account yet. Create one first (in another terminal or after stopping this):")
        print("    python auth.py create-admin\n")
    server = ThreadingHTTPServer((HOST, PORT), partial(Handler, directory=os.path.join(ROOT, "webapp")))
    url = f"http://localhost:{PORT}"
    print(f"Doubt Radar running at {url}")
    print(f"AI tutor: {'ON (' + provider + ' / ' + answer_model + ')' if answer_fn else 'OFF (no API key found)'}")
    print(f"Student sign-up: {'open' if ALLOW_SIGNUP else 'off (admins create accounts)'}")
    print("Press Ctrl+C to stop.", flush=True)
    if "--no-browser" not in sys.argv and not ON_RENDER:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
