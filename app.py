"""Eduable: teacher dashboard (prototype).

Run:  python app.py      then open http://127.0.0.1:5000

Accounts, lessons and class codes live in eduable.db (SQLite). A signing key is
created in .secret_key on first run. Never share or commit either file.
Set EDUABLE_HTTPS=1 when you serve it over https so cookies are marked Secure.
"""
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import badges
import inference

BASE = os.path.dirname(os.path.abspath(__file__))
HASH_METHOD = "pbkdf2:sha256:600000"
DUMMY_HASH = generate_password_hash("not-a-real-password", method=HASH_METHOD)
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O and no 1/I
NEEDS = {"dyslexia": "Dyslexia", "visual": "Visual impairment"}
THEMES = ("auto", "light", "dark")
GRADES = range(3, 11)
NAV = [
    ("dashboard", "Home", "home"),
    ("create", "Create", "plus"),
    ("lessons", "Lessons", "grid"),
    ("students", "Students", "users"),
    ("profile", "Profile", "user"),
]
SECTIONS = [
    ("profile", "Edit profile", "user"),
    ("password", "Password", "key"),
    ("code", "Class code", "users"),
    ("defaults", "Teaching defaults", "sliders"),
    ("appearance", "Appearance", "sun"),
    ("account", "Account", "logout"),
]


def load_secret():
    env = os.environ.get("EDUABLE_SECRET")
    if env:
        return env
    path = os.path.join(BASE, ".secret_key")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(path, "w", encoding="utf-8") as f:
        f.write(key)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


app = Flask(__name__)
app.secret_key = load_secret()
app.config.update(
    DB_PATH=os.environ.get("EDUABLE_DB", os.path.join(BASE, "eduable.db")),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("EDUABLE_HTTPS") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(days=14),
    MAX_CONTENT_LENGTH=64 * 1024,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS teachers(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  school TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  bio TEXT NOT NULL DEFAULT '',
  join_code TEXT NOT NULL UNIQUE,
  default_grade INTEGER NOT NULL DEFAULT 5,
  default_need TEXT NOT NULL DEFAULT 'dyslexia',
  theme TEXT NOT NULL DEFAULT 'auto',
  created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lessons(
  id TEXT PRIMARY KEY,
  teacher_id INTEGER NOT NULL REFERENCES teachers(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  text TEXT NOT NULL,
  grade INTEGER NOT NULL,
  need TEXT NOT NULL,
  approved INTEGER NOT NULL DEFAULT 0,
  created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lessons_teacher ON lessons(teacher_id);
CREATE TABLE IF NOT EXISTS students(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  teacher_id INTEGER NOT NULL REFERENCES teachers(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  class_name TEXT NOT NULL,
  joined TEXT NOT NULL,
  prefs TEXT NOT NULL DEFAULT '{}',
  last_seen TEXT NOT NULL DEFAULT '',
  seconds INTEGER NOT NULL DEFAULT 0,
  last_beat REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS student_badges(
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  badge TEXT NOT NULL,
  earned TEXT NOT NULL,
  PRIMARY KEY(student_id, badge)
);
CREATE TABLE IF NOT EXISTS lesson_progress(
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  lesson_id TEXT NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
  position INTEGER NOT NULL DEFAULT 0,
  total INTEGER NOT NULL DEFAULT 0,
  done INTEGER NOT NULL DEFAULT 0,
  updated TEXT NOT NULL,
  PRIMARY KEY(student_id, lesson_id)
);
"""

# Display settings a student can choose. The server checks every value, so a
# crafted request cannot store anything else.
PREF_DEFAULTS = {"font": "atkinson", "size": 24, "line": 1.9, "letter": 0.04, "theme": "paper", "speed": 0.8, "focus": False, "avatar": 0}
PREF_FONTS = ("atkinson", "opendyslexic", "verdana", "arial")
PREF_THEMES = ("paper", "mist", "night", "contrast")
PREF_SPEEDS = (0.6, 0.7, 0.8, 1.0, 1.2)
MAX_STUDENTS = 300
JOIN_FAILS = {}  # ip -> timestamps; stops people guessing class codes



# ---------------------------------------------------------------- database
def connect():
    conn = sqlite3.connect(app.config["DB_PATH"])
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    with closing(connect()) as conn:
        conn.executescript(SCHEMA)
        # Databases made before the student side existed lack these columns.
        have = {r["name"] for r in conn.execute("PRAGMA table_info(students)")}
        if "prefs" not in have:
            conn.execute("ALTER TABLE students ADD COLUMN prefs TEXT NOT NULL DEFAULT '{}'")
        if "last_seen" not in have:
            conn.execute("ALTER TABLE students ADD COLUMN last_seen TEXT NOT NULL DEFAULT ''")
        if "seconds" not in have:
            conn.execute("ALTER TABLE students ADD COLUMN seconds INTEGER NOT NULL DEFAULT 0")
        if "last_beat" not in have:
            conn.execute("ALTER TABLE students ADD COLUMN last_beat REAL NOT NULL DEFAULT 0")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_students_identity "
            "ON students(teacher_id, lower(name), lower(class_name))"
        )
        conn.commit()


def db():
    if "db" not in g:
        g.db = connect()
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_code():
    for _ in range(30):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not db().execute("SELECT 1 FROM teachers WHERE join_code=?", (code,)).fetchone():
            return code
    raise RuntimeError("Could not make a unique class code")


# ---------------------------------------------------------------- template helpers
@app.template_filter("fmtcode")
def fmtcode(code):
    return f"{code[:3]}-{code[3:]}"


@app.template_filter("initials")
def initials(name):
    parts = [p for p in re.split(r"\s+", (name or "").strip()) if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


@app.template_filter("fmtdate")
def fmtdate(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%d %b %Y").lstrip("0")
    except (TypeError, ValueError):
        return ""


@app.template_filter("needlabel")
def needlabel(need):
    return NEEDS.get(need, need)


@app.template_filter("hm")
def hm(seconds):
    return badges.fmt_time(seconds)


@app.template_filter("ago")
def ago(iso):
    try:
        then = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return "never"
    secs = (datetime.now(timezone.utc) - then).total_seconds()
    if secs < 90:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 86400:
        return f"{int(secs // 3600)} h ago"
    days = int(secs // 86400)
    return "yesterday" if days == 1 else f"{days} days ago"


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@app.context_processor
def inject():
    return {
        "teacher": current_teacher(),
        "student": current_student(),
        "csrf_token": csrf_token,
        "nav_items": NAV,
        "needs": NEEDS,
    }


# ---------------------------------------------------------------- security
@app.before_request
def csrf_protect():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
        expected = session.get("csrf", "")
        if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
            if request.path.startswith("/api/"):
                return jsonify(error="Your session expired. Refresh the page and try again."), 400
            return render_template("error.html", title="Session expired", message="Go back, refresh the page and try again."), 400


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "font-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'self'; frame-ancestors 'none'"
    )
    if not request.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


FAILS = {}
ADAPTS = {}  # teacher id -> timestamps; caps model spend per teacher
ADAPT_LIMIT = int(os.environ.get("EDUABLE_ADAPT_PER_HOUR", "30"))


def adapt_limited(teacher_id):
    now = time.time()
    if len(ADAPTS) > 5000:
        ADAPTS.clear()
    recent = [t for t in ADAPTS.get(teacher_id, []) if now - t < 3600]
    if len(recent) >= ADAPT_LIMIT:
        ADAPTS[teacher_id] = recent
        return True
    recent.append(now)
    ADAPTS[teacher_id] = recent
    return False


def too_many_fails(key):
    now = time.time()
    if len(FAILS) > 5000:
        FAILS.clear()
    FAILS[key] = [t for t in FAILS.get(key, []) if now - t < 600]
    return len(FAILS[key]) >= 5


def record_fail(key):
    FAILS.setdefault(key, []).append(time.time())


def safe_next(target):
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("dashboard")


def current_teacher():
    if "teacher" in g:
        return g.teacher
    g.teacher = None
    tid = session.get("tid")
    if tid:
        row = db().execute("SELECT * FROM teachers WHERE id=?", (tid,)).fetchone()
        if row:
            g.teacher = row
        else:
            session.pop("tid", None)
    return g.teacher


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_teacher():
            if request.path.startswith("/api/"):
                return jsonify(error="Please log in again."), 401
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)

    return wrapped


def current_student():
    if "student" in g:
        return g.student
    g.student = None
    sid = session.get("sid")
    if sid:
        row = db().execute(
            "SELECT s.*, t.name AS teacher_name, t.school AS school FROM students s "
            "JOIN teachers t ON t.id = s.teacher_id WHERE s.id=?", (sid,)
        ).fetchone()
        if row:
            g.student = row
        else:
            session.pop("sid", None)
    return g.student


def student_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_student():
            if request.path.startswith("/api/"):
                return jsonify(error="Please join your class again."), 401
            return redirect(url_for("join", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def get_prefs(row):
    prefs = dict(PREF_DEFAULTS)
    try:
        saved = json.loads(row["prefs"] or "{}")
    except (TypeError, ValueError):
        saved = {}
    clean = clean_prefs(saved) if isinstance(saved, dict) else {}
    prefs.update(clean)
    return prefs


def clean_prefs(d):
    """Keep only valid values. Anything else is dropped, never stored."""
    out = {}
    if d.get("font") in PREF_FONTS:
        out["font"] = d["font"]
    if d.get("theme") in PREF_THEMES:
        out["theme"] = d["theme"]
    try:
        if "size" in d and 16 <= int(d["size"]) <= 56:
            out["size"] = int(d["size"])
        if "line" in d and 1.4 <= float(d["line"]) <= 2.8:
            out["line"] = round(float(d["line"]), 2)
        if "letter" in d and 0 <= float(d["letter"]) <= 0.2:
            out["letter"] = round(float(d["letter"]), 3)
        if "speed" in d and float(d["speed"]) in PREF_SPEEDS:
            out["speed"] = float(d["speed"])
    except (TypeError, ValueError):
        pass
    if isinstance(d.get("focus"), bool):
        out["focus"] = d["focus"]
    if isinstance(d.get("avatar"), int) and not isinstance(d.get("avatar"), bool) and 0 <= d["avatar"] <= 5:
        out["avatar"] = d["avatar"]
    return out


def start_session(teacher_id):
    session.clear()  # new session on login stops session fixation
    session.permanent = True
    session["tid"] = teacher_id
    session["csrf"] = secrets.token_urlsafe(32)


# ---------------------------------------------------------------- validation
def squash(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def valid_email(email):
    return len(email) <= 254 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}", email) is not None


def check_profile(name, school, email, bio=""):
    if not 2 <= len(name) <= 60:
        return "Enter your full name (2 to 60 characters)."
    if not 2 <= len(school) <= 100:
        return "Enter your school name (2 to 100 characters)."
    if not valid_email(email):
        return "Enter a valid email address."
    if len(bio) > 160:
        return "Bio can be up to 160 characters."
    return None


def check_password(password):
    if len(password) < 8:
        return "Use at least 8 characters for your password."
    if len(password) > 128:
        return "Password can be up to 128 characters."
    return None


def body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def parse_grade(value):
    try:
        grade = int(value)
    except (TypeError, ValueError):
        return None
    return grade if grade in GRADES else None


# ---------------------------------------------------------------- auth pages
@app.get("/")
def index():
    if current_teacher():
        return redirect(url_for("dashboard"))
    if current_student():
        return redirect(url_for("student_home"))
    return redirect(url_for("login"))


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if current_teacher():
        return redirect(url_for("dashboard"))
    values = {"name": "", "school": "", "email": ""}
    error = None
    status = 200
    if request.method == "POST":
        values["name"] = squash(request.form.get("name"))
        values["school"] = squash(request.form.get("school"))
        values["email"] = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        error = check_profile(values["name"], values["school"], values["email"]) or check_password(password)
        if not error:
            try:
                cur = db().execute(
                    "INSERT INTO teachers(name, school, email, password_hash, join_code, created) VALUES(?,?,?,?,?,?)",
                    (values["name"], values["school"], values["email"],
                     generate_password_hash(password, method=HASH_METHOD), new_code(), now_iso()),
                )
                db().commit()
                start_session(cur.lastrowid)
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                db().rollback()
                error = "An account with this email already exists. Log in instead."
        status = 400
    return render_template("signup.html", error=error, v=values), status


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_teacher():
        return redirect(url_for("dashboard"))
    error = None
    email = ""
    status = 200
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()[:254]
        password = request.form.get("password") or ""
        key = f"{email}|{request.remote_addr}"
        if too_many_fails(key):
            error = "Too many tries. Wait 10 minutes, then try again."
            status = 429
        else:
            row = db().execute("SELECT * FROM teachers WHERE email=?", (email,)).fetchone()
            ok = check_password_hash(row["password_hash"] if row else DUMMY_HASH, password)
            if row and ok:
                FAILS.pop(key, None)
                start_session(row["id"])
                return redirect(safe_next(request.args.get("next")))
            record_fail(key)
            error = "Email or password is wrong."
            status = 400
    return render_template("login.html", mode="teacher", error=error, email=email, v=None, nxt=""), status


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- teacher pages
@app.get("/dashboard")
@login_required
def dashboard():
    t = current_teacher()
    stats = db().execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(approved),0) AS approved FROM lessons WHERE teacher_id=?", (t["id"],)
    ).fetchone()
    students = db().execute("SELECT COUNT(*) FROM students WHERE teacher_id=?", (t["id"],)).fetchone()[0]
    recent = db().execute(
        "SELECT * FROM lessons WHERE teacher_id=? ORDER BY created DESC, rowid DESC LIMIT 5", (t["id"],)
    ).fetchall()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(timespec="seconds")
    cls = db().execute(
        "SELECT COALESCE(SUM(seconds),0) AS secs, "
        "COALESCE(SUM(CASE WHEN last_seen >= ? THEN 1 ELSE 0 END),0) AS active "
        "FROM students WHERE teacher_id=?", (cutoff, t["id"]),
    ).fetchone()
    earned = db().execute(
        "SELECT COUNT(*) FROM student_badges b JOIN students s ON s.id=b.student_id WHERE s.teacher_id=?", (t["id"],)
    ).fetchone()[0]
    activity = db().execute(
        "SELECT s.name, s.class_name, l.title, p.done, p.position, p.total, p.updated "
        "FROM lesson_progress p JOIN students s ON s.id=p.student_id JOIN lessons l ON l.id=p.lesson_id "
        "WHERE s.teacher_id=? ORDER BY p.updated DESC LIMIT 6", (t["id"],),
    ).fetchall()
    return render_template(
        "dashboard.html", total=stats["total"], approved=stats["approved"],
        drafts=stats["total"] - stats["approved"], students=students, recent=recent,
        class_seconds=cls["secs"], active_week=cls["active"], badges_earned=earned, activity=activity,
    )


@app.get("/create")
@login_required
def create():
    return render_template("create.html")


@app.get("/lessons")
@login_required
def lessons():
    rows = db().execute(
        "SELECT * FROM lessons WHERE teacher_id=? ORDER BY created DESC, rowid DESC", (current_teacher()["id"],)
    ).fetchall()
    return render_template("lessons.html", lessons=rows)


@app.get("/students")
@login_required
def students():
    tid = current_teacher()["id"]
    rows = db().execute(
        "SELECT s.*, (SELECT COUNT(*) FROM lesson_progress p JOIN lessons l ON l.id=p.lesson_id "
        "WHERE p.student_id=s.id AND p.done=1 AND l.approved=1) AS finished, "
        "(SELECT COUNT(*) FROM student_badges b WHERE b.student_id=s.id) AS badge_count "
        "FROM students s WHERE s.teacher_id=? ORDER BY s.joined DESC",
        (tid,),
    ).fetchall()
    approved = db().execute("SELECT COUNT(*) FROM lessons WHERE teacher_id=? AND approved=1", (tid,)).fetchone()[0]
    return render_template("students.html", students=rows, approved=approved)


@app.get("/profile")
@login_required
def profile():
    t = current_teacher()
    stats = db().execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(approved),0) AS approved FROM lessons WHERE teacher_id=?", (t["id"],)
    ).fetchone()
    count = db().execute("SELECT COUNT(*) FROM students WHERE teacher_id=?", (t["id"],)).fetchone()[0]
    tiles = db().execute(
        "SELECT * FROM lessons WHERE teacher_id=? AND approved=1 ORDER BY created DESC, rowid DESC LIMIT 12", (t["id"],)
    ).fetchall()
    return render_template("profile.html", total=stats["total"], approved=stats["approved"], students=count, tiles=tiles)


@app.get("/settings")
@app.get("/settings/<section>")
@login_required
def settings(section=None):
    if section is not None and section not in [s[0] for s in SECTIONS]:
        abort(404)
    return render_template("settings.html", sections=SECTIONS, section=section or "profile", has_detail=section is not None)


# ---------------------------------------------------------------- lesson API
@app.post("/api/adapt")
@login_required
def api_adapt():
    d = body()
    text = str(d.get("text") or "").strip()
    grade = parse_grade(d.get("grade", 5))
    need = d.get("need") if d.get("need") in NEEDS else "dyslexia"
    if not text:
        return jsonify(error="Paste some lesson text first."), 400
    if len(text) > 8000:
        return jsonify(error="Keep the lesson under 8000 characters for now."), 400
    if grade is None:
        return jsonify(error="Choose a grade from 3 to 10."), 400
    if adapt_limited(current_teacher()["id"]):
        return jsonify(error=f"You have reached {ADAPT_LIMIT} adaptations this hour. Try again later."), 429
    return jsonify(inference.adapt(text, grade, need))


@app.post("/api/lessons")
@login_required
def api_lessons_create():
    d = body()
    title = squash(d.get("title"))
    text = str(d.get("text") or "").strip()
    grade = parse_grade(d.get("grade", 5))
    need = d.get("need") if d.get("need") in NEEDS else None
    if not title or len(title) > 120:
        return jsonify(error="Give the lesson a title (up to 120 characters)."), 400
    if not text or len(text) > 8000:
        return jsonify(error="The lesson text is empty or longer than 8000 characters."), 400
    if grade is None or need is None:
        return jsonify(error="Choose a grade and a learner need."), 400
    lesson_id = secrets.token_hex(6)
    db().execute(
        "INSERT INTO lessons(id, teacher_id, title, text, grade, need, approved, created) VALUES(?,?,?,?,?,?,?,?)",
        (lesson_id, current_teacher()["id"], title, text, grade, need, 1 if d.get("approved") is True else 0, now_iso()),
    )
    db().commit()
    return jsonify(ok=True, id=lesson_id), 201


@app.post("/api/lessons/<lesson_id>/approve")
@login_required
def api_lessons_approve(lesson_id):
    cur = db().execute(
        "UPDATE lessons SET approved=1 WHERE id=? AND teacher_id=?", (lesson_id, current_teacher()["id"])
    )
    db().commit()
    if cur.rowcount == 0:
        return jsonify(error="Lesson not found."), 404
    return jsonify(ok=True)


@app.delete("/api/lessons/<lesson_id>")
@login_required
def api_lessons_delete(lesson_id):
    cur = db().execute("DELETE FROM lessons WHERE id=? AND teacher_id=?", (lesson_id, current_teacher()["id"]))
    db().commit()
    if cur.rowcount == 0:
        return jsonify(error="Lesson not found."), 404
    return jsonify(ok=True)


# ---------------------------------------------------------------- settings API
@app.post("/api/settings/profile")
@login_required
def api_settings_profile():
    d = body()
    name, school = squash(d.get("name")), squash(d.get("school"))
    email = str(d.get("email") or "").strip().lower()
    bio = str(d.get("bio") or "").strip()
    err = check_profile(name, school, email, bio)
    if err:
        return jsonify(error=err), 400
    try:
        db().execute(
            "UPDATE teachers SET name=?, school=?, email=?, bio=? WHERE id=?",
            (name, school, email, bio, current_teacher()["id"]),
        )
        db().commit()
    except sqlite3.IntegrityError:
        db().rollback()
        return jsonify(error="Another account already uses this email."), 409
    return jsonify(ok=True)


@app.post("/api/settings/password")
@login_required
def api_settings_password():
    d = body()
    current, new, confirm = (str(d.get(k) or "") for k in ("current", "new", "confirm"))
    t = current_teacher()
    if not check_password_hash(t["password_hash"], current):
        return jsonify(error="Your current password is wrong."), 400
    err = check_password(new)
    if err:
        return jsonify(error=err), 400
    if new != confirm:
        return jsonify(error="The new passwords do not match."), 400
    if new == current:
        return jsonify(error="Choose a password you have not used here."), 400
    db().execute(
        "UPDATE teachers SET password_hash=? WHERE id=?", (generate_password_hash(new, method=HASH_METHOD), t["id"])
    )
    db().commit()
    return jsonify(ok=True)


@app.post("/api/settings/defaults")
@login_required
def api_settings_defaults():
    d = body()
    grade = parse_grade(d.get("grade"))
    need = d.get("need")
    if grade is None or need not in NEEDS:
        return jsonify(error="Choose a grade from 3 to 10 and a learner need."), 400
    db().execute(
        "UPDATE teachers SET default_grade=?, default_need=? WHERE id=?", (grade, need, current_teacher()["id"])
    )
    db().commit()
    return jsonify(ok=True)


@app.post("/api/settings/appearance")
@login_required
def api_settings_appearance():
    theme = body().get("theme")
    if theme not in THEMES:
        return jsonify(error="Choose light, dark or match device."), 400
    db().execute("UPDATE teachers SET theme=? WHERE id=?", (theme, current_teacher()["id"]))
    db().commit()
    return jsonify(ok=True)


@app.post("/api/settings/code/regenerate")
@login_required
def api_settings_code():
    code = new_code()
    db().execute("UPDATE teachers SET join_code=? WHERE id=?", (code, current_teacher()["id"]))
    db().commit()
    return jsonify(ok=True, code=fmtcode(code))


@app.post("/api/account/delete")
@login_required
def api_account_delete():
    t = current_teacher()
    if not check_password_hash(t["password_hash"], str(body().get("password") or "")):
        return jsonify(error="Your password is wrong. Nothing was deleted."), 400
    db().execute("DELETE FROM teachers WHERE id=?", (t["id"],))
    db().commit()
    session.clear()
    return jsonify(ok=True)


# ---------------------------------------------------------------- student side
def join_blocked(ip):
    now = time.time()
    if len(JOIN_FAILS) > 5000:
        JOIN_FAILS.clear()
    JOIN_FAILS[ip] = [t for t in JOIN_FAILS.get(ip, []) if now - t < 600]
    return len(JOIN_FAILS[ip]) >= 8


def safe_student_next(target):
    if target and re.fullmatch(r"/student(/(profile|settings|[0-9a-f]{12}))?", target):
        return target
    return url_for("student_home")


@app.route("/join", methods=["GET", "POST"])
def join():
    nxt = request.values.get("next", "")
    values = {"name": "", "class_name": "", "code": ""}
    error = None
    status = 200
    if request.method == "POST":
        values["name"] = squash(request.form.get("name"))
        values["class_name"] = squash(request.form.get("class_name"))
        raw_code = re.sub(r"[\s-]", "", request.form.get("code") or "").upper()
        values["code"] = raw_code
        ip = request.remote_addr or "?"
        if join_blocked(ip):
            error = "Too many tries. Wait a few minutes, then ask your teacher to check the code."
            status = 429
        elif not 2 <= len(values["name"]) <= 40:
            error = "Type your name (2 to 40 letters)."
            status = 400
        elif not 1 <= len(values["class_name"]) <= 20:
            error = "Type your class, for example 6B."
            status = 400
        else:
            teacher = None
            if re.fullmatch(f"[{CODE_ALPHABET}]{{6}}", raw_code):
                teacher = db().execute("SELECT id FROM teachers WHERE join_code=?", (raw_code,)).fetchone()
            if not teacher:
                JOIN_FAILS.setdefault(ip, []).append(time.time())
                error = "That code does not match a class. Check it with your teacher."
                status = 400
            else:
                # Same name and class means the same student, so progress follows them to another device.
                row = db().execute(
                    "SELECT id FROM students WHERE teacher_id=? AND lower(name)=lower(?) AND lower(class_name)=lower(?)",
                    (teacher["id"], values["name"], values["class_name"]),
                ).fetchone()
                if row:
                    sid = row["id"]
                else:
                    count = db().execute("SELECT COUNT(*) FROM students WHERE teacher_id=?", (teacher["id"],)).fetchone()[0]
                    if count >= MAX_STUDENTS:
                        return render_template(
                            "login.html", mode="student", error="This class is full. Ask your teacher.", v=values, nxt=nxt, email=""
                        ), 400
                    cur = db().execute(
                        "INSERT INTO students(teacher_id, name, class_name, joined, last_seen) VALUES(?,?,?,?,?)",
                        (teacher["id"], values["name"], values["class_name"], now_iso(), now_iso()),
                    )
                    sid = cur.lastrowid
                db().commit()
                session["sid"] = sid
                session.permanent = True
                session["csrf"] = secrets.token_urlsafe(32)
                return redirect(safe_student_next(nxt))
    return render_template("login.html", mode="student", error=error, v=values, nxt=nxt, email=""), status


@app.post("/student/leave")
def student_leave():
    session.pop("sid", None)
    return redirect(url_for("join"))


def lessons_for(student):
    return db().execute(
        "SELECT l.id, l.title, l.need, l.grade, l.created, l.text, "
        "COALESCE(p.position,0) AS position, COALESCE(p.total,0) AS total, COALESCE(p.done,0) AS done, p.updated AS touched "
        "FROM lessons l LEFT JOIN lesson_progress p ON p.lesson_id=l.id AND p.student_id=? "
        "WHERE l.teacher_id=? AND l.approved=1 ORDER BY l.created DESC, l.rowid DESC",
        (student["id"], student["teacher_id"]),
    ).fetchall()


def student_totals(student_id):
    finished = db().execute(
        "SELECT COUNT(*) FROM lesson_progress p JOIN lessons l ON l.id=p.lesson_id "
        "WHERE p.student_id=? AND p.done=1 AND l.approved=1", (student_id,)
    ).fetchone()[0]
    seconds = db().execute("SELECT seconds FROM students WHERE id=?", (student_id,)).fetchone()[0]
    return finished, seconds


def award(student_id):
    """Give every badge the student now qualifies for. Returns only the ones that are new."""
    finished, seconds = student_totals(student_id)
    have = {r["badge"] for r in db().execute("SELECT badge FROM student_badges WHERE student_id=?", (student_id,))}
    new = [k for k in badges.reached(finished, seconds) if k not in have]
    for key in new:
        db().execute("INSERT OR IGNORE INTO student_badges(student_id, badge, earned) VALUES(?,?,?)", (student_id, key, now_iso()))
    if new:
        db().commit()
    return [badges.BY_KEY[k] for k in new]


def badge_json(items):
    return [{k: b[k] for k in ("key", "name", "blurb", "kind", "tier")} for b in items]


@app.get("/student")
@student_required
def student_home():
    s = current_student()
    db().execute("UPDATE students SET last_seen=? WHERE id=?", (now_iso(), s["id"]))
    db().commit()
    rows = lessons_for(s)
    resume = None
    for r in rows:
        if not r["done"] and r["touched"] and r["total"] and r["position"] < r["total"]:
            if resume is None or r["touched"] > resume["touched"]:
                resume = r
    finished, seconds = student_totals(s["id"])
    earned = {r["badge"] for r in db().execute("SELECT badge FROM student_badges WHERE student_id=?", (s["id"],))}
    nxt = badges.next_badge(finished, seconds, earned)
    return render_template(
        "student_home.html", lessons=rows, resume=resume, prefs=get_prefs(s), finished=finished, seconds=seconds,
        earned_count=len(earned), badge_total=len(badges.BADGES), nxt=nxt,
    )


@app.get("/student/profile")
@student_required
def student_profile():
    s = current_student()
    finished, seconds = student_totals(s["id"])
    got = {r["badge"]: r["earned"] for r in db().execute("SELECT badge, earned FROM student_badges WHERE student_id=?", (s["id"],))}
    groups = {"lessons": [], "hours": []}
    for b in badges.BADGES:
        _, frac, text = badges.progress(b, finished, seconds)
        groups[b["kind"]].append({**b, "earned": got.get(b["key"]), "frac": int(frac * 100), "text": text})
    return render_template(
        "student_profile.html", prefs=get_prefs(s), groups=groups, finished=finished, seconds=seconds,
        earned_count=len(got), badge_total=len(badges.BADGES),
    )


@app.get("/student/settings")
@student_required
def student_settings():
    return render_template("student_settings.html", prefs=get_prefs(current_student()), back=safe_student_next(request.args.get("back", "")))


@app.get("/student/<lesson_id>")
@student_required
def student_read(lesson_id):
    s = current_student()
    row = db().execute(
        "SELECT * FROM lessons WHERE id=? AND approved=1 AND teacher_id=?", (lesson_id, s["teacher_id"])
    ).fetchone()
    if not row:
        abort(404)
    prog = db().execute(
        "SELECT position, total, done FROM lesson_progress WHERE student_id=? AND lesson_id=?", (s["id"], lesson_id)
    ).fetchone()
    return render_template("student_read.html", lesson=row, prefs=get_prefs(s), prog=prog)


@app.post("/api/student/prefs")
@student_required
def api_student_prefs():
    s = current_student()
    d = body()
    if not isinstance(d, dict) or not d:
        return jsonify(error="Nothing to save."), 400
    merged = get_prefs(s)
    merged.update(clean_prefs(d))
    db().execute("UPDATE students SET prefs=? WHERE id=?", (json.dumps(merged), s["id"]))
    db().commit()
    return jsonify(ok=True, prefs=merged)


@app.post("/api/student/progress")
@student_required
def api_student_progress():
    s = current_student()
    d = body()
    lesson_id = str(d.get("lesson_id") or "")
    try:
        position, total = int(d.get("position")), int(d.get("total"))
    except (TypeError, ValueError):
        return jsonify(error="Bad progress."), 400
    if not (0 <= position <= total <= 1000):
        return jsonify(error="Bad progress."), 400
    ok = db().execute(
        "SELECT 1 FROM lessons WHERE id=? AND approved=1 AND teacher_id=?", (lesson_id, s["teacher_id"])
    ).fetchone()
    if not ok:
        return jsonify(error="Lesson not found."), 404
    done = 1 if d.get("done") is True else 0
    db().execute(
        "INSERT INTO lesson_progress(student_id, lesson_id, position, total, done, updated) VALUES(?,?,?,?,?,?) "
        "ON CONFLICT(student_id, lesson_id) DO UPDATE SET position=excluded.position, total=excluded.total, "
        "done=MAX(lesson_progress.done, excluded.done), updated=excluded.updated",
        (s["id"], lesson_id, position, total, done, now_iso()),
    )
    db().execute("UPDATE students SET last_seen=? WHERE id=?", (now_iso(), s["id"]))
    db().commit()
    return jsonify(ok=True, badges=badge_json(award(s["id"])))


@app.post("/api/student/heartbeat")
@student_required
def api_student_heartbeat():
    """Credit learning time. The server never credits more than the real time that has passed,
    so a script cannot grant itself hours by sending big numbers."""
    s = current_student()
    try:
        claimed = int(body().get("seconds"))
    except (TypeError, ValueError):
        return jsonify(error="Bad time."), 400
    if not 1 <= claimed <= 60:
        return jsonify(error="Bad time."), 400
    now = time.time()
    row = db().execute("SELECT seconds, last_beat FROM students WHERE id=?", (s["id"],)).fetchone()
    credited = 0
    if not row["last_beat"] or now - row["last_beat"] >= 5:
        credited = claimed if not row["last_beat"] else min(claimed, int(now - row["last_beat"] + 1))
        credited = max(0, min(credited, 30))
        db().execute(
            "UPDATE students SET seconds=seconds+?, last_beat=?, last_seen=? WHERE id=?",
            (credited, now, now_iso(), s["id"]),
        )
        db().commit()
    total = row["seconds"] + credited
    return jsonify(ok=True, credited=credited, total=total, label=badges.fmt_time(total), badges=badge_json(award(s["id"])))


# ---------------------------------------------------------------- teacher: manage students
@app.delete("/api/students/<int:student_id>")
@login_required
def api_students_delete(student_id):
    cur = db().execute("DELETE FROM students WHERE id=? AND teacher_id=?", (student_id, current_teacher()["id"]))
    db().commit()
    if cur.rowcount == 0:
        return jsonify(error="Student not found."), 404
    return jsonify(ok=True)


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", title="Page not found", message="That page does not exist or is not shared."), 404


init_db()

if __name__ == "__main__":
    # debug stays off: the Werkzeug debugger lets anyone who can reach it run code.
    app.run(host="127.0.0.1", port=5000, debug=False)
