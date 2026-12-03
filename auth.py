"""Accounts, login sessions and chat history, stored in SQLite (data/app.db).

Roles
  admin    sees everything: chat, analytics, every user's chat history, can create accounts
  student  sees only the AI tutor chat and their own history

Chats are grouped into conversations (like any chatbot): each conversation has a title and its own
memory, so follow-up questions are answered in context. One row in `chats` is one turn: the
student's message and the AI's answer.

Create the first admin from the terminal (the password is typed privately, never echoed):
  python auth.py create-admin
Other commands:
  python auth.py create-user        # add a student or admin
  python auth.py list               # show all accounts
  python auth.py reset-password     # set a new password for an account
"""
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time

DB_PATH = os.environ.get("DOUBT_RADAR_DB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "app.db")
SESSION_DAYS = 7
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
MIN_PASSWORD = 8

_init_lock = threading.Lock()
_initialized = False


def db():
    """A fresh connection per call: safe across the server's threads."""
    global _initialized
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("pragma foreign_keys = on")
    if not _initialized:
        with _init_lock:
            if not _initialized:
                _create_tables(con)
                _initialized = True
    return con


def _create_tables(con):
    con.execute("pragma journal_mode = wal")
    con.executescript("""
        create table if not exists users (
            id            integer primary key,
            username      text unique not null collate nocase,
            password_hash text not null,
            role          text not null check (role in ('admin', 'student')),
            created_at    integer not null
        );
        create table if not exists sessions (
            token_hash text primary key,
            user_id    integer not null references users(id) on delete cascade,
            expires_at integer not null
        );
        create table if not exists chats (
            id         integer primary key,
            user_id    integer not null references users(id) on delete cascade,
            created_at integer not null,
            question   text not null,
            answer     text not null,
            tags       text,
            model      text,
            seconds    real,
            rating     text check (rating in ('up', 'down'))
        );
        create index if not exists chats_user_idx on chats (user_id, created_at);
    """)
    # Photo doubts (added later): older databases get the column added in place
    if "image" not in [r[1] for r in con.execute("pragma table_info(chats)")]:
        con.execute("alter table chats add column image text")  # file name in data/uploads, or null
    # Conversations (added later)
    con.executescript("""
        create table if not exists conversations (
            id         integer primary key,
            user_id    integer not null references users(id) on delete cascade,
            title      text not null,
            created_at integer not null,
            updated_at integer not null
        );
        create index if not exists conversations_user_idx on conversations (user_id, updated_at);
    """)
    if "conversation_id" not in [r[1] for r in con.execute("pragma table_info(chats)")]:
        con.execute("alter table chats add column conversation_id integer references conversations(id) on delete cascade")
    con.execute("create index if not exists chats_conv_idx on chats (conversation_id, id)")
    # Chats from before conversations existed: one "Earlier chats" conversation per user
    for r in con.execute("""select user_id, min(created_at) as first, max(created_at) as last
                            from chats where conversation_id is null group by user_id""").fetchall():
        cid = con.execute("insert into conversations (user_id, title, created_at, updated_at) values (?, ?, ?, ?)",
                          (r["user_id"], "Earlier chats", r["first"], r["last"])).lastrowid
        con.execute("update chats set conversation_id = ? where user_id = ? and conversation_id is null", (cid, r["user_id"]))
    con.commit()


# ---------- Passwords (scrypt: slow on purpose, so stolen hashes are hard to crack) ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password(secrets.token_hex(8))  # used so unknown usernames take as long as wrong passwords


# ---------- Users ----------
class AuthError(Exception):
    pass


def validate(username: str, password: str):
    if not USERNAME_RE.match(username or ""):
        raise AuthError("Username must be 3-32 characters: letters, numbers, _ . -")
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"Password must be at least {MIN_PASSWORD} characters.")
    if len(password) > 200:
        raise AuthError("Password is too long.")


def create_user(username: str, password: str, role: str = "student") -> int:
    validate(username, password)
    if role not in ("admin", "student"):
        raise AuthError("Role must be admin or student.")
    with db() as con:
        try:
            cur = con.execute("insert into users (username, password_hash, role, created_at) values (?, ?, ?, ?)",
                              (username, hash_password(password), role, int(time.time())))
            return cur.lastrowid
        except sqlite3.IntegrityError:
            raise AuthError("That username is taken.")


def set_password(username: str, password: str):
    validate(username, password)
    with db() as con:
        cur = con.execute("update users set password_hash = ? where username = ?", (hash_password(password), username))
        if not cur.rowcount:
            raise AuthError("No such user.")
        con.execute("delete from sessions where user_id = (select id from users where username = ?)", (username,))


def has_admin() -> bool:
    with db() as con:
        return con.execute("select 1 from users where role = 'admin' limit 1").fetchone() is not None


# Slow down password guessing: after 5 failures for a username, lock it for a few minutes.
_failures = {}
_fail_lock = threading.Lock()


def login(username: str, password: str):
    """Returns (session_token, user) or raises AuthError."""
    key = (username or "").lower()
    with _fail_lock:
        count, until = _failures.get(key, (0, 0))
        if until > time.time():
            raise AuthError(f"Too many failed attempts. Try again in {int(until - time.time()) // 60 + 1} min.")
    with db() as con:
        row = con.execute("select * from users where username = ?", (username or "",)).fetchone()
    ok = verify_password(password or "", row["password_hash"] if row else _DUMMY_HASH) and row is not None
    if not ok:
        with _fail_lock:
            count += 1
            _failures[key] = (count, time.time() + 300 if count >= 5 else 0)
        time.sleep(0.5)
        raise AuthError("Wrong username or password.")
    with _fail_lock:
        _failures.pop(key, None)
    token = secrets.token_urlsafe(32)
    with db() as con:
        con.execute("delete from sessions where expires_at < ?", (int(time.time()),))
        con.execute("insert into sessions values (?, ?, ?)",
                    (_token_hash(token), row["id"], int(time.time()) + SESSION_DAYS * 86400))
    return token, public_user(row)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()  # only the hash is stored: a leaked DB can't log anyone in


def user_for_token(token: str):
    if not token:
        return None
    with db() as con:
        row = con.execute("""select u.* from sessions s join users u on u.id = s.user_id
                             where s.token_hash = ? and s.expires_at > ?""", (_token_hash(token), int(time.time()))).fetchone()
    return public_user(row) if row else None


def logout(token: str):
    with db() as con:
        con.execute("delete from sessions where token_hash = ?", (_token_hash(token or ""),))


def public_user(row):
    return {"id": row["id"], "username": row["username"], "role": row["role"]}


# ---------- Chats ----------
UPLOADS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "uploads")
IMAGE_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
IMAGE_MIME = {v: k for k, v in IMAGE_EXT.items()}


def save_image(data: bytes, mime: str) -> str:
    """Store a photo under a random name (never the user's file name). Returns the name."""
    os.makedirs(UPLOADS, exist_ok=True)
    name = secrets.token_hex(16) + IMAGE_EXT[mime]
    with open(os.path.join(UPLOADS, name), "wb") as f:
        f.write(data)
    return name


def chat_image(chat_id, user_id=None):
    """(path, mime) of a chat's photo. With user_id, only if that user owns the chat (admins pass None)."""
    with db() as con:
        sql, args = "select image from chats where id = ?", [chat_id]
        if user_id is not None:
            sql, args = sql + " and user_id = ?", args + [user_id]
        row = con.execute(sql, args).fetchone()
    if not row or not row["image"]:
        return None
    name = os.path.basename(row["image"])
    path = os.path.join(UPLOADS, name)
    return (path, IMAGE_MIME.get(os.path.splitext(name)[1])) if os.path.exists(path) else None


def save_chat(user_id, conversation_id, question, answer, tags, model, seconds, image=None) -> int:
    now = int(time.time())
    with db() as con:
        cur = con.execute("""insert into chats (user_id, conversation_id, created_at, question, answer, tags, model, seconds, image)
                             values (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                          (user_id, conversation_id, now, question, answer, json.dumps(tags), model, seconds, image))
        con.execute("update conversations set updated_at = ? where id = ?", (now, conversation_id))
        return cur.lastrowid


def replace_answer(chat_id, answer, model, seconds):
    """Regenerate: the new answer takes the old one's place (and its rating is cleared)."""
    with db() as con:
        con.execute("update chats set answer = ?, model = ?, seconds = ?, rating = null where id = ?",
                    (answer, model, seconds, chat_id))


def rate_chat(user_id, chat_id, rating) -> bool:
    with db() as con:
        cur = con.execute("update chats set rating = ? where id = ? and user_id = ?", (rating, chat_id, user_id))
        return cur.rowcount == 1


def chat_row(row):
    return {"id": row["id"], "conversation_id": row["conversation_id"], "created_at": row["created_at"], "question": row["question"], "answer": row["answer"],
            "tags": json.loads(row["tags"] or "{}"), "model": row["model"], "seconds": row["seconds"], "rating": row["rating"],
            "has_image": bool(row["image"])}


def chats_for(user_id, limit=50):
    with db() as con:
        rows = con.execute("select * from chats where user_id = ? order by created_at desc, id desc limit ?", (user_id, limit)).fetchall()
    return [chat_row(r) for r in reversed(rows)]


# ---------- Conversations ----------
TITLE_MAX = 80


def clean_title(title: str) -> str:
    title = " ".join(str(title or "").split())
    return (title[:TITLE_MAX - 1] + "…") if len(title) > TITLE_MAX else title


def create_conversation(user_id, title="New chat") -> dict:
    now = int(time.time())
    title = clean_title(title) or "New chat"
    with db() as con:
        cid = con.execute("insert into conversations (user_id, title, created_at, updated_at) values (?, ?, ?, ?)",
                          (user_id, title, now, now)).lastrowid
    return {"id": cid, "title": title, "created_at": now, "updated_at": now}


def conversations_for(user_id, limit=200):
    with db() as con:
        rows = con.execute("""select c.id, c.title, c.created_at, c.updated_at, count(m.id) as turns
                              from conversations c left join chats m on m.conversation_id = c.id
                              where c.user_id = ? group by c.id having turns > 0
                              order by c.updated_at desc, c.id desc limit ?""", (user_id, limit)).fetchall()
    return [{k: r[k] for k in r.keys()} for r in rows]


def get_conversation(user_id, conversation_id):
    """The conversation and all its turns, only if user_id owns it. None otherwise."""
    with db() as con:
        conv = con.execute("select id, title, created_at, updated_at from conversations where id = ? and user_id = ?",
                           (conversation_id, user_id)).fetchone()
        if not conv:
            return None
        rows = con.execute("select * from chats where conversation_id = ? order by id", (conversation_id,)).fetchall()
    return {**{k: conv[k] for k in conv.keys()}, "chats": [chat_row(r) for r in rows]}


def conversation_turns(conversation_id, before_id=None, limit=10):
    """The last `limit` turns as model context: [{role: user|ai, text}], oldest first."""
    with db() as con:
        sql, args = "select question, answer from chats where conversation_id = ? and answer != ''", [conversation_id]
        if before_id is not None:
            sql, args = sql + " and id < ?", args + [before_id]
        rows = con.execute(sql + " order by id desc limit ?", args + [limit]).fetchall()
    out = []
    for r in reversed(rows):
        out += [{"role": "user", "text": r["question"]}, {"role": "ai", "text": r["answer"]}]
    return out


def last_chat(user_id, conversation_id):
    with db() as con:
        row = con.execute("select * from chats where conversation_id = ? and user_id = ? order by id desc limit 1",
                          (conversation_id, user_id)).fetchone()
    return chat_row(row) if row else None


def rename_conversation(user_id, conversation_id, title) -> bool:
    title = clean_title(title)
    if not title:
        return False
    with db() as con:
        return con.execute("update conversations set title = ? where id = ? and user_id = ?",
                           (title, conversation_id, user_id)).rowcount == 1


def delete_conversation(user_id, conversation_id) -> bool:
    """Deletes the conversation, its turns and their photos."""
    with db() as con:
        images = [r["image"] for r in con.execute("select image from chats where conversation_id = ? and user_id = ? and image is not null",
                                                  (conversation_id, user_id))]
        con.execute("delete from chats where conversation_id = ? and user_id = ?", (conversation_id, user_id))
        ok = con.execute("delete from conversations where id = ? and user_id = ?", (conversation_id, user_id)).rowcount == 1
    for name in images:
        try:
            os.remove(os.path.join(UPLOADS, os.path.basename(name)))
        except OSError:
            pass
    return ok


def users_overview():
    with db() as con:
        rows = con.execute("""
            select u.id, u.username, u.role, u.created_at,
                   count(c.id) as questions, max(c.created_at) as last_active,
                   sum(c.rating = 'up') as ups, sum(c.rating = 'down') as downs
            from users u left join chats c on c.user_id = u.id
            group by u.id order by last_active desc nulls last, u.created_at desc""").fetchall()
    return [{k: r[k] for k in r.keys()} for r in rows]


# ---------- Command line ----------
def _ask_password():
    while True:
        p1 = getpass.getpass("Password (min 8 characters, hidden while typing): ")
        p2 = getpass.getpass("Repeat password: ")
        if p1 != p2:
            print("Passwords don't match, try again.")
            continue
        return p1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    try:
        if cmd in ("create-admin", "create-user"):
            role = "admin" if cmd == "create-admin" else (input("Role [student/admin] (default student): ").strip() or "student")
            username = input("Username: ").strip()
            create_user(username, _ask_password(), role)
            print(f"Created {role} '{username}'.")
        elif cmd == "reset-password":
            username = input("Username: ").strip()
            set_password(username, _ask_password())
            print(f"Password updated for '{username}'. They have been logged out everywhere.")
        elif cmd == "list":
            for u in users_overview():
                print(f"  {u['username']:20} {u['role']:8} questions: {u['questions']}")
        else:
            print(__doc__)
    except AuthError as e:
        sys.exit(f"Error: {e}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nCancelled.")


if __name__ == "__main__":
    main(sys.argv)
