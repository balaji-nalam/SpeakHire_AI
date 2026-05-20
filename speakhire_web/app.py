import os
import random
import re
import sqlite3
from functools import wraps
from pathlib import Path
from urllib.parse import urljoin

from flask import Flask, Response, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash


def load_env_files():
    current_dir = Path(__file__).resolve().parent
    for env_path in (current_dir / ".env", current_dir.parent / ".env"):
        if not env_path.exists():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


load_env_files()

try:
    from google import genai
except ImportError:
    genai = None


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "speakhire.db")))

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY", "speakhire-dev-secret")
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True

SITE_URL = os.getenv("SITE_URL", "http://127.0.0.1:5000")
GOOGLE_SITE_VERIFICATION = os.getenv("GOOGLE_SITE_VERIFICATION", "paste-google-verification-code-here")
app.config["SESSION_COOKIE_SECURE"] = SITE_URL.startswith("https://")

QUESTION_BANK = {
    "hr": [
        "Tell me about yourself in a confident and professional way.",
        "Why do you want to work with our company?",
        "What are your top strengths for this role?",
        "Tell me about a time you handled pressure at work or in college.",
        "How would your teammates describe your communication style?",
    ],
    "technical": [
        "Explain one project you are proud of and the exact result you delivered.",
        "How do you solve a difficult problem when you do not know the answer yet?",
        "Describe a technical mistake you made and what you learned from it.",
        "How do you explain a technical topic to a non-technical person?",
        "What do you do when deadlines are tight but quality still matters?",
    ],
    "behavioral": [
        "Tell me about a time you led something, even if it was a small task.",
        "Describe a conflict you handled and what happened in the end.",
        "Give an example of when you took initiative without being asked.",
        "Tell me about a time you failed and how you recovered.",
        "Describe a moment when you had to adapt quickly to change.",
    ],
}

TRACK_LABELS = {
    "hr": "HR Introduction",
    "technical": "Technical Round",
    "behavioral": "Behavioral Round",
}

FOCUS_TIPS = {
    "fluency": "Use full sentences and keep your rhythm steady.",
    "confidence": "Speak with direct language and avoid soft filler phrases.",
    "grammar": "Keep verb tenses consistent and choose shorter, clean sentences.",
    "storytelling": "Use a simple structure: situation, action, result.",
}

PAYMENT_PLANS = [
    {
        "name": "Starter",
        "price": "Free",
        "tag": "Best to start",
        "features": [
            "Daily interview practice",
            "Basic speaking feedback",
            "Live transcript",
            "Instant confidence score",
        ],
        "cta": "Start Free",
    },
    {
        "name": "SpeakHire Pro",
        "price": "Rs 199 / month",
        "tag": "Most popular",
        "features": [
            "Advanced AI speaking corrections",
            "Premium interview question packs",
            "Saved practice history",
            "Sharpened vocabulary and grammar coaching",
        ],
        "cta": "Go Pro",
    },
]

FAQS = [
    {
        "q": "Is there a free plan?",
        "a": "Yes. Users can start practicing interview English for free before choosing Pro.",
    },
    {
        "q": "What does Pro unlock?",
        "a": "Pro gives deeper AI feedback, premium question packs, saved practice history, and sharper coaching tools.",
    },
    {
        "q": "Can I use my voice?",
        "a": "Yes. In supported browsers, microphone input works directly in the practice dashboard.",
    },
]

TESTIMONIALS = [
    {
        "name": "Asha",
        "role": "Graduate Job Seeker",
        "quote": "I stopped freezing in interviews because the AI gave me a safer place to practice first.",
    },
    {
        "name": "Rahul",
        "role": "Junior Developer",
        "quote": "The technical interview practice helped me sound more direct and more professional.",
    },
    {
        "name": "Niharika",
        "role": "Career Switcher",
        "quote": "The best part was getting feedback right after I answered instead of waiting for a tutor.",
    },
]


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


app.teardown_appcontext(close_db)


def init_db():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE_PATH)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            plan_name TEXT NOT NULL DEFAULT 'Starter',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS practice_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            track TEXT NOT NULL,
            focus TEXT NOT NULL,
            level TEXT NOT NULL,
            answer TEXT NOT NULL,
            coach_reply TEXT NOT NULL,
            confidence_score INTEGER NOT NULL,
            clarity_score INTEGER NOT NULL,
            filler_count INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        """
    )
    db.commit()
    db.close()


init_db()


def build_genai_client():
    api_key = os.getenv("GEMINI_API_KEY", "")
    if genai is None or not api_key or "paste_your" in api_key:
        return None
    try:
        return genai.Client(api_key=api_key)
    except Exception:
        return None


GENAI_CLIENT = build_genai_client()


def clamp(value, minimum, maximum):
    return max(minimum, min(maximum, value))


def normalize_track(track):
    if track in QUESTION_BANK:
        return track
    return "hr"


def normalize_focus(focus):
    if focus in FOCUS_TIPS:
        return focus
    return "fluency"


def next_question(track, index):
    questions = QUESTION_BANK[normalize_track(track)]
    return questions[index % len(questions)]


def analyze_answer(answer, focus):
    words = re.findall(r"[A-Za-z']+", answer.lower())
    word_count = len(words)
    unique_ratio = len(set(words)) / max(1, word_count)
    filler_patterns = ["um", "uh", "like", "actually", "basically", "you know", "sort of", "kind of"]
    filler_count = sum(answer.lower().count(pattern) for pattern in filler_patterns)
    structure_words = {"first", "because", "then", "finally", "result", "therefore", "example"}
    action_words = {"led", "built", "improved", "organized", "resolved", "created", "delivered", "managed"}
    structure_hits = sum(1 for word in words if word in structure_words)
    action_hits = sum(1 for word in words if word in action_words)

    confidence_score = clamp(44 + min(word_count, 50) + action_hits * 5 - filler_count * 7, 18, 98)
    clarity_score = clamp(46 + int(unique_ratio * 28) + structure_hits * 6 - filler_count * 5, 20, 99)

    strengths = []
    improvements = []

    if word_count >= 28:
        strengths.append("You gave enough detail to sound more interview-ready.")
    if filler_count <= 1:
        strengths.append("Your delivery feels cleaner with lower filler-word use.")
    if structure_hits >= 1:
        strengths.append("Your answer has structure, which makes it easier to follow.")
    if action_hits >= 1:
        strengths.append("You used action verbs, which makes your experience sound stronger.")

    if word_count < 18:
        improvements.append("Add one example or result so your answer feels complete.")
    if filler_count >= 2:
        improvements.append("Reduce filler words like 'um' or 'actually' to sound more confident.")
    if structure_hits == 0:
        improvements.append("Use a simple structure such as situation, action, and result.")
    if unique_ratio < 0.42:
        improvements.append("Use slightly stronger vocabulary instead of repeating the same words.")

    if not strengths:
        strengths.append("Your answer is a solid start and can become stronger with one more clear example.")
    if not improvements:
        improvements.append("Keep this structure and add one stronger final result next time.")

    upgrade_samples = {
        "fluency": "Sample upgrade: 'In that role, I communicated clearly with the team and stayed calm under pressure.'",
        "confidence": "Sample upgrade: 'I handled that challenge directly, prioritized the work, and delivered on time.'",
        "grammar": "Sample upgrade: 'I worked on the project for three months, and it improved customer response time.'",
        "storytelling": "Sample upgrade: 'The situation was urgent, I organized the tasks, and the final result was a successful launch.'",
    }

    verdict = "Strong answer"
    if confidence_score < 55 or clarity_score < 55:
        verdict = "Needs more polish"
    elif confidence_score > 75 and clarity_score > 75:
        verdict = "Interview-ready momentum"

    return {
        "wordCount": word_count,
        "fillerCount": filler_count,
        "confidenceScore": confidence_score,
        "clarityScore": clarity_score,
        "strengths": strengths[:3],
        "improvements": improvements[:3],
        "sampleUpgrade": upgrade_samples[normalize_focus(focus)],
        "verdict": verdict,
    }


def local_coach_reply(track, level, focus, feedback):
    lead = {
        "Needs more polish": "You have the right idea, but the answer needs stronger English structure.",
        "Strong answer": "That answer is moving in the right direction.",
        "Interview-ready momentum": "That sounded confident and convincing.",
    }[feedback["verdict"]]
    focus_tip = FOCUS_TIPS[normalize_focus(focus)]
    closing = random.choice(
        [
            "Keep your next answer a little sharper and more specific.",
            "Try to sound calm, direct, and professional.",
            "One concrete example will make your English sound much stronger.",
        ]
    )
    return f"{lead} {focus_tip} {closing}"


def gemini_coach_reply(track, level, focus, answer, feedback, history):
    if GENAI_CLIENT is None:
        return None

    compact_history = []
    for item in history[-6:]:
        role = item.get("role", "user")
        content = item.get("content", "").strip()
        if content:
            compact_history.append(f"{role.title()}: {content}")

    prompt = f"""
You are SpeakHire, a supportive English interview coach.
The learner is practicing the {TRACK_LABELS[normalize_track(track)]} at {level} level.
Their focus area is {focus}.

Recent conversation:
{chr(10).join(compact_history) if compact_history else "No prior context."}

Latest learner answer:
{answer}

Speaking metrics:
- confidence score: {feedback["confidenceScore"]}
- clarity score: {feedback["clarityScore"]}
- filler count: {feedback["fillerCount"]}
- verdict: {feedback["verdict"]}

Respond in under 85 words.
Do 3 things:
1. Encourage the learner.
2. Give one English improvement tip.
3. Suggest one stronger way to phrase their idea.
Do not ask the next question.
""".strip()

    try:
        response = GENAI_CLIENT.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        text = getattr(response, "text", "") or ""
        return text.strip() or None
    except Exception:
        return None


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    row = get_db().execute(
        "SELECT id, full_name, email, plan_name, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    return row


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            flash("Please log in to access your interview dashboard.", "warning")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapped


@app.context_processor
def inject_globals():
    return {
        "current_user": current_user(),
        "google_site_verification": GOOGLE_SITE_VERIFICATION,
        "site_url": SITE_URL.rstrip("/"),
    }


def absolute_url(path):
    return urljoin(SITE_URL.rstrip("/") + "/", path.lstrip("/"))


def dashboard_metrics(user_id):
    db = get_db()
    totals = db.execute(
        """
        SELECT COUNT(*) AS total_sessions,
               COALESCE(AVG(confidence_score), 0) AS avg_confidence,
               COALESCE(AVG(clarity_score), 0) AS avg_clarity
        FROM practice_sessions
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    recent = db.execute(
        """
        SELECT track, level, focus, confidence_score, clarity_score, created_at
        FROM practice_sessions
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 5
        """,
        (user_id,),
    ).fetchall()
    return totals, recent


@app.route("/")
def home():
    schema_data = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "SpeakHire AI",
        "url": SITE_URL,
        "description": "Practice interview English with AI speaking feedback, voice input, and premium coaching plans.",
    }
    return render_template(
        "index.html",
        ai_ready=GENAI_CLIENT is not None,
        payment_plans=PAYMENT_PLANS,
        faqs=FAQS,
        testimonials=TESTIMONIALS,
        schema_data=schema_data,
        page_title="SpeakHire AI | Practice English for Interviews",
        page_description="A professional AI website to practice interview English with voice feedback, HR rounds, technical rounds, and a Pro plan for stronger speaking results.",
        canonical_url=absolute_url("/"),
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user() is not None:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT id, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "error")
        else:
            session["user_id"] = user["id"]
            flash("Welcome back. Your dashboard is ready.", "success")
            return redirect(url_for("dashboard"))

    return render_template(
        "login.html",
        page_title="Login | SpeakHire AI",
        page_description="Login to SpeakHire AI and continue practicing English for interviews with saved speaking progress.",
        canonical_url=absolute_url("/login"),
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user() is not None:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if len(full_name) < 2:
            flash("Please enter your full name.", "error")
        elif "@" not in email:
            flash("Please enter a valid email address.", "error")
        elif len(password) < 6:
            flash("Password should be at least 6 characters.", "error")
        else:
            try:
                db = get_db()
                db.execute(
                    "INSERT INTO users (full_name, email, password_hash) VALUES (?, ?, ?)",
                    (full_name, email, generate_password_hash(password)),
                )
                db.commit()
                user = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
                session["user_id"] = user["id"]
                flash("Account created. Start your interview practice now.", "success")
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                flash("That email is already registered. Try logging in instead.", "error")

    return render_template(
        "register.html",
        page_title="Create Account | SpeakHire AI",
        page_description="Create a SpeakHire AI account to practice interview English, save speaking progress, and upgrade to Pro.",
        canonical_url=absolute_url("/register"),
    )


@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    totals, recent = dashboard_metrics(user["id"])
    return render_template(
        "dashboard.html",
        ai_ready=GENAI_CLIENT is not None,
        payment_plans=PAYMENT_PLANS,
        totals=totals,
        recent=recent,
        page_title="Dashboard | SpeakHire AI",
        page_description="Practice interview English, track speaking scores, and upgrade to SpeakHire Pro from your dashboard.",
        canonical_url=absolute_url("/dashboard"),
    )


@app.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))


@app.post("/upgrade")
@login_required
def upgrade():
    plan_name = request.form.get("plan_name", "SpeakHire Pro")
    db = get_db()
    db.execute("UPDATE users SET plan_name = ? WHERE id = ?", (plan_name, session["user_id"]))
    db.commit()
    flash(f"{plan_name} has been enabled for this local build. Connect a real payment gateway before launch.", "success")
    return redirect(url_for("dashboard"))


@app.post("/api/interview/start")
@login_required
def start_interview():
    payload = request.get_json(silent=True) or {}
    track = normalize_track(payload.get("track"))
    level = payload.get("level", "Beginner")
    focus = normalize_focus(payload.get("focus"))

    intro = (
        f"Welcome to SpeakHire. We are starting a {TRACK_LABELS[track]} mock interview at {level} level. "
        f"Your focus today is {focus}. Speak naturally and I will coach your English after every answer."
    )

    return jsonify(
        {
            "intro": intro,
            "question": next_question(track, 0),
            "provider": "Gemini" if GENAI_CLIENT is not None else "Local Coach",
        }
    )


@app.post("/api/interview/respond")
@login_required
def respond_to_answer():
    payload = request.get_json(silent=True) or {}
    answer = (payload.get("answer") or "").strip()
    if not answer:
        return jsonify({"error": "Please send an answer first."}), 400

    track = normalize_track(payload.get("track"))
    level = payload.get("level", "Beginner")
    focus = normalize_focus(payload.get("focus"))
    turn_index = int(payload.get("turnIndex", 0))
    history = payload.get("history") or []

    feedback = analyze_answer(answer, focus)
    coach_reply = gemini_coach_reply(track, level, focus, answer, feedback, history)
    provider = "Gemini"
    if not coach_reply:
        coach_reply = local_coach_reply(track, level, focus, feedback)
        provider = "Local Coach"

    db = get_db()
    db.execute(
        """
        INSERT INTO practice_sessions (
            user_id, track, focus, level, answer, coach_reply, confidence_score, clarity_score, filler_count
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session["user_id"],
            track,
            focus,
            level,
            answer,
            coach_reply,
            feedback["confidenceScore"],
            feedback["clarityScore"],
            feedback["fillerCount"],
        ),
    )
    db.commit()

    return jsonify(
        {
            "coachReply": coach_reply,
            "nextQuestion": next_question(track, turn_index + 1),
            "feedback": feedback,
            "provider": provider,
        }
    )


@app.route("/robots.txt")
def robots():
    content = f"User-agent: *\nAllow: /\nSitemap: {absolute_url('/sitemap.xml')}\n"
    return Response(content, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap():
    pages = ["/", "/login", "/register"]
    body = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for page in pages:
        body.append("<url>")
        body.append(f"<loc>{absolute_url(page)}</loc>")
        body.append("</url>")
    body.append("</urlset>")
    return Response("\n".join(body), mimetype="application/xml")


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(debug=True)
