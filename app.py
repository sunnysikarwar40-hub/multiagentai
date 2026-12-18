from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Flask, g, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
CATEGORIES = {"General", "Action Item", "Meeting Notes", "Idea", "Client", "Follow-up"}
COLORS = {"#5878f4", "#26a99a", "#9368d8", "#ee9d53", "#df6d77", "#3d9bc9"}
PRIORITIES = {"high", "medium", "low"}
STATUSES = {"todo", "inprogress", "completed"}
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
EMAIL_PATTERN = re.compile(r"^[^\s@]{1,100}@[^\s@.]{1,100}(?:\.[^\s@.]{1,50})+$")

# A small in-memory guard is useful for this single-process local build. Production
# deployments should use a shared rate limiter at the proxy or application layer.
_AUTH_ATTEMPTS: dict[str, list[float]] = {}
_AUTH_LOCK = threading.Lock()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_id() -> str:
    return uuid.uuid4().hex


def valid_timezone(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 80:
        raise ValueError("Choose a valid time zone.")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Choose a valid time zone.")
    return value


def valid_iso_date(value: Any, field: str) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a date.")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError(f"{field} must be a valid date.")


def valid_iso_time(value: Any, field: str) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a time.")
    try:
        return datetime.strptime(value, "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValueError(f"{field} must be a valid time.")


def clean_text(value: Any, field: str, maximum: int, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text.")
    result = value.strip() if required else value.strip()
    if required and not result:
        raise ValueError(f"{field} is required.")
    if len(result) > maximum:
        raise ValueError(f"{field} must be {maximum} characters or fewer.")
    return result


def require_json_object() -> dict[str, Any]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Send a JSON object in the request body.")
    return data


def api_error(message: str, status: int, code: str | None = None):
    payload: dict[str, Any] = {"error": message}
    if code:
        payload["code"] = code
    return jsonify(payload), status


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    secret_from_env = os.environ.get("SECRET_KEY")
    if not secret_from_env:
        # Persist a random development signing key outside the packaged source.
        key_path = Path(app.instance_path) / "dev-secret.key"
        if key_path.exists():
            secret_from_env = key_path.read_text(encoding="utf-8").strip()
        else:
            secret_from_env = secrets.token_urlsafe(48)
            key_path.write_text(secret_from_env, encoding="utf-8")
            try:
                key_path.chmod(0o600)
            except OSError:
                pass

    default_db = Path(app.instance_path) / "multiagentai.sqlite3"
    app.config.update(
        SECRET_KEY=secret_from_env,
        DATABASE=os.environ.get("DATABASE_PATH", str(default_db)),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0").lower() in {"1", "true", "yes"},
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        ENABLE_DEMO=os.environ.get("ENABLE_DEMO", "1").lower() not in {"0", "false", "no"},
    )
    if test_config:
        app.config.update(test_config)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    def connect_db() -> sqlite3.Connection:
        db = sqlite3.connect(app.config["DATABASE"], timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 15000")
        return db

    def get_db() -> sqlite3.Connection:
        if "db" not in g:
            g.db = connect_db()
        return g.db

    @app.teardown_appcontext
    def close_db(_error: BaseException | None = None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def init_db() -> None:
        db = connect_db()
        try:
            schema = (BASE_DIR / "schema.sql").read_text(encoding="utf-8")
            db.executescript(schema)
            db.commit()
        finally:
            db.close()

    def csrf_token() -> str:
        token = session.get("csrf_token")
        if not isinstance(token, str) or len(token) < 32:
            token = secrets.token_urlsafe(32)
            session["csrf_token"] = token
        return token

    def require_owner(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            user_id = session.get("user_id")
            if not isinstance(user_id, int):
                return api_error("Please sign in to continue.", 401, "authentication_required")
            user = get_db().execute(
                "SELECT id, display_name, email, timezone, selected_company FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if not user:
                session.clear()
                return api_error("Your session has expired. Please sign in again.", 401, "session_expired")
            g.owner = user
            return fn(*args, **kwargs)
        return wrapped

    @app.before_request
    def protect_api_writes():
        if request.path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            supplied = request.headers.get("X-CSRF-Token", "")
            expected = session.get("csrf_token", "")
            if not supplied or not expected or not hmac.compare_digest(supplied, expected):
                return api_error("Request security token is missing or expired. Refresh the page and try again.", 403, "csrf_failed")
        return None

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def limited(key: str, maximum: int = 10, window_seconds: int = 900) -> bool:
        now = time.monotonic()
        with _AUTH_LOCK:
            attempts = [stamp for stamp in _AUTH_ATTEMPTS.get(key, []) if now - stamp < window_seconds]
            _AUTH_ATTEMPTS[key] = attempts
            return len(attempts) >= maximum

    def record_auth_failure(key: str) -> None:
        now = time.monotonic()
        with _AUTH_LOCK:
            _AUTH_ATTEMPTS.setdefault(key, []).append(now)

    def clear_auth_failures(key: str) -> None:
        with _AUTH_LOCK:
            _AUTH_ATTEMPTS.pop(key, None)

    def auth_key(email: str) -> str:
        return f"{request.remote_addr or 'unknown'}:{email.lower()}"

    def public_user(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "displayName": row["display_name"],
            "email": row["email"],
            "timeZone": row["timezone"],
        }

    def user_state(user_id: int) -> dict[str, Any]:
        db = get_db()
        user = db.execute(
            "SELECT id, display_name, email, timezone, selected_company FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not user:
            raise LookupError("Owner account was not found.")
        companies = [
            {
                "id": row["id"], "name": row["name"], "description": row["description"],
                "color": row["color"], "archived": bool(row["archived"]),
                "createdAt": row["created_at"], "archivedAt": row["archived_at"],
            }
            for row in db.execute(
                "SELECT * FROM companies WHERE owner_id = ? ORDER BY archived ASC, name COLLATE NOCASE",
                (user_id,),
            ).fetchall()
        ]
        tasks = [
            {
                "id": row["id"], "companyId": row["company_id"], "title": row["title"],
                "description": row["description"], "dueDate": row["due_date"], "dueTime": row["due_time"],
                "priority": row["priority"], "status": row["status"], "pinned": bool(row["pinned"]),
                "deleted": bool(row["deleted"]), "sourceNoteId": row["source_note_id"],
                "createdAt": row["created_at"], "updatedAt": row["updated_at"],
            }
            for row in db.execute(
                "SELECT * FROM tasks WHERE owner_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        ]
        notes = [
            {
                "id": row["id"], "companyId": row["company_id"], "title": row["title"],
                "content": row["content"], "category": row["category"], "pinned": bool(row["pinned"]),
                "createdAt": row["created_at"], "updatedAt": row["updated_at"],
                "convertedTaskId": row["converted_task_id"], "convertedAt": row["converted_at"],
            }
            for row in db.execute(
                "SELECT * FROM notes WHERE owner_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        ]
        selected = user["selected_company"] or "all"
        if selected != "all" and not any(c["id"] == selected and not c["archived"] for c in companies):
            selected = "all"
        return {
            "user": public_user(user),
            "csrfToken": csrf_token(),
            "state": {
                "version": 2,
                "selectedCompany": selected,
                "settings": {"displayName": user["display_name"], "timeZone": user["timezone"]},
                "companies": companies,
                "tasks": tasks,
                "notes": notes,
            },
        }

    def seed_sample_data(db: sqlite3.Connection, user_id: int, timezone_name: str) -> None:
        today = datetime.now(ZoneInfo(timezone_name)).date()
        companies = [
            (new_id(), "MarketPlusAI", "Software, websites & growth", "#5878f4"),
            (new_id(), "Pure Reach Connect", "Digital services & client delivery", "#26a99a"),
            (new_id(), "MetaX", "Community, events & coordination", "#9368d8"),
        ]
        by_name = {name: company_id for company_id, name, _description, _color in companies}
        now = utc_now()
        for company_id, name, description, color in companies:
            db.execute(
                "INSERT INTO companies (id, owner_id, name, description, color, archived, created_at) VALUES (?, ?, ?, ?, ?, 0, ?)",
                (company_id, user_id, name, description, color, now),
            )
        task_data = [
            ("MarketPlusAI", "Review the new landing page wireframes", "Check the hero message, mobile layout, and sign-up flow before sharing feedback.", 0, "15:30", "high", "inprogress", True),
            ("Pure Reach Connect", "Send the updated proposal to the client", "Include the revised delivery milestones and service options.", -1, "17:00", "high", "todo", False),
            ("MetaX", "Prepare the community event announcement", "Finalize copy and collect the latest event details.", 0, None, "medium", "todo", False),
            ("Pure Reach Connect", "Review social content calendar", "Approve next week’s post schedule and creative notes.", 2, "11:00", "medium", "todo", True),
            ("MarketPlusAI", "Share development update with the project owner", "Summarize completed work, open questions, and next steps.", 1, None, "low", "todo", False),
            ("MetaX", "Confirm poster artwork with the events group", "", 4, None, "low", "inprogress", False),
            ("MarketPlusAI", "Capture the client feedback from last review", "", -2, None, "medium", "completed", False),
        ]
        for company_name, title, description, offset, due_time, priority, status, pinned in task_data:
            db.execute(
                "INSERT INTO tasks (id, owner_id, company_id, title, description, due_date, due_time, priority, status, pinned, deleted, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
                (new_id(), user_id, by_name[company_name], title, description, (today + timedelta(days=offset)).isoformat(), due_time, priority, status, int(pinned), now, now),
            )
        note_data = [
            ("MarketPlusAI", "Client portal ideas", "Keep the first version calm and focused. A clear project overview, helpful status labels, and one obvious contact path should come before advanced features.", "Idea", True),
            ("Pure Reach Connect", "Proposal follow-up actions", "Confirm the revised scope.\nSend the updated timeline.\nAsk the client to choose a kickoff date.", "Action Item", False),
            ("MetaX", "Event planning notes", "The venue is confirmed. Check poster dimensions before sending the final announcement. Keep the member follow-up list current.", "Meeting Notes", False),
            ("Pure Reach Connect", "Brand assets to request", "Ask for the latest logo files, approved colour palette, and updated team portraits.", "Follow-up", True),
        ]
        for company_name, title, content, category, pinned in note_data:
            db.execute(
                "INSERT INTO notes (id, owner_id, company_id, title, content, category, pinned, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (new_id(), user_id, by_name[company_name], title, content, category, int(pinned), now, now),
            )

    def start_authenticated_session(user_id: int) -> dict[str, Any]:
        session.clear()
        session["user_id"] = int(user_id)
        csrf_token()
        return user_state(user_id)

    def validate_password(password: Any) -> str:
        if not isinstance(password, str) or len(password) < 12 or len(password) > 256:
            raise ValueError("Use a password between 12 and 256 characters.")
        strength = sum([
            len(password) >= 12,
            bool(re.search(r"[a-z]", password) and re.search(r"[A-Z]", password)),
            bool(re.search(r"\d", password)),
            bool(re.search(r"[^A-Za-z0-9]", password)),
        ])
        if strength < 3:
            raise ValueError("Use a longer password with a mix of letters, numbers, and symbols.")
        return password

    def validate_email(email: Any) -> str:
        if not isinstance(email, str):
            raise ValueError("Enter a valid email address.")
        email = email.strip().lower()
        if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
            raise ValueError("Enter a valid email address.")
        return email

    @app.get("/")
    def index():
        return send_from_directory(BASE_DIR, "index.html")

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True, "service": "MultiAgentAI Task Manager", "database": "sqlite"})

    @app.get("/api/auth/csrf")
    def get_csrf():
        return jsonify({"csrfToken": csrf_token()})

    @app.post("/api/auth/register")
    def register():
        try:
            body = require_json_object()
            display_name = clean_text(body.get("displayName"), "Name", 60, required=True)
            email = validate_email(body.get("email"))
            password = validate_password(body.get("password"))
            timezone_name = valid_timezone(body.get("timeZone") or "Asia/Kolkata")
        except ValueError as exc:
            return api_error(str(exc), 400, "invalid_input")
        key = auth_key(email)
        if limited(key):
            return api_error("Too many account attempts. Please wait and try again.", 429, "rate_limited")
        db = get_db()
        try:
            with db:
                cursor = db.execute(
                    "INSERT INTO users (display_name, email, password_hash, timezone, selected_company, created_at) VALUES (?, ?, ?, ?, 'all', ?)",
                    (display_name, email, generate_password_hash(password, method="scrypt"), timezone_name, utc_now()),
                )
                user_id = int(cursor.lastrowid)
                if body.get("seedDemo", True) is True:
                    seed_sample_data(db, user_id, timezone_name)
            clear_auth_failures(key)
        except sqlite3.IntegrityError:
            record_auth_failure(key)
            return api_error("An account with this email already exists.", 409, "email_exists")
        session_data = start_authenticated_session(user_id)
        return jsonify({"user": session_data["user"], "csrfToken": session_data["csrfToken"]}), 201

    @app.post("/api/auth/login")
    def login():
        try:
            body = require_json_object()
            email = validate_email(body.get("email"))
            password = body.get("password")
            if not isinstance(password, str) or not password or len(password) > 256:
                raise ValueError("Invalid email or password.")
        except ValueError as exc:
            return api_error(str(exc), 400, "invalid_input")
        key = auth_key(email)
        if limited(key):
            return api_error("Too many sign-in attempts. Wait 15 minutes, then try again.", 429, "rate_limited")
        user = get_db().execute("SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,)).fetchone()
        if not user or not check_password_hash(user["password_hash"], password):
            record_auth_failure(key)
            return api_error("Invalid email or password.", 401, "invalid_credentials")
        clear_auth_failures(key)
        session_data = start_authenticated_session(int(user["id"]))
        return jsonify({"user": session_data["user"], "csrfToken": session_data["csrfToken"]})

    @app.post("/api/auth/demo")
    def demo_login():
        if not app.config["ENABLE_DEMO"]:
            return api_error("Demo access is disabled on this deployment.", 404, "not_found")
        demo_key = f"demo:{request.remote_addr or 'unknown'}"
        if limited(demo_key, maximum=5, window_seconds=900):
            return api_error("Too many demo workspaces were created from this address. Try again later.", 429, "rate_limited")
        record_auth_failure(demo_key)
        db = get_db()
        email = f"demo-{uuid.uuid4().hex}@example.invalid"
        password = secrets.token_urlsafe(48)
        with db:
            cursor = db.execute(
                "INSERT INTO users (display_name, email, password_hash, timezone, selected_company, created_at) VALUES (?, ?, ?, ?, 'all', ?)",
                ("Demo Owner", email, generate_password_hash(password, method="scrypt"), "Asia/Kolkata", utc_now()),
            )
            user_id = int(cursor.lastrowid)
            seed_sample_data(db, user_id, "Asia/Kolkata")
        session_data = start_authenticated_session(user_id)
        return jsonify({"user": session_data["user"], "csrfToken": session_data["csrfToken"]}), 201

    @app.post("/api/auth/logout")
    def logout():
        session.clear()
        token = csrf_token()
        return jsonify({"ok": True, "csrfToken": token})

    @app.post("/api/auth/forgot-password")
    def forgot_password():
        # No email provider is configured in this project. Do not pretend a message was sent.
        return jsonify({"message": "Password recovery email is not configured yet. Ask the workspace administrator to reset your account."})

    @app.get("/api/bootstrap")
    @require_owner
    def bootstrap():
        return jsonify(user_state(int(g.owner["id"])))

    @app.put("/api/workspace")
    @require_owner
    def save_workspace():
        """Validate and atomically save the signed-in owner's current workspace snapshot.

        This deliberately small MVP sync endpoint keeps the original UI simple while the
        server owns the database, validates every owner/company relationship, and commits
        a complete update in one transaction. For large datasets or collaboration, split
        this into resource-level endpoints and use revision checks.
        """
        owner_id = int(g.owner["id"])
        try:
            body = require_json_object()
            if not isinstance(body.get("companies"), list) or not isinstance(body.get("tasks"), list) or not isinstance(body.get("notes"), list):
                raise ValueError("Workspace must include companies, tasks, and notes lists.")
            companies_in = body["companies"]
            tasks_in = body["tasks"]
            notes_in = body["notes"]
            if len(companies_in) > 200 or len(tasks_in) > 10000 or len(notes_in) > 5000:
                raise ValueError("Workspace is larger than the supported prototype limit.")
            settings = body.get("settings") or {}
            if not isinstance(settings, dict):
                raise ValueError("Workspace settings must be an object.")
            display_name = clean_text(settings.get("displayName"), "Display name", 60, required=True)
            timezone_name = valid_timezone(settings.get("timeZone") or "Asia/Kolkata")

            cleaned_companies: list[dict[str, Any]] = []
            company_ids: set[str] = set()
            company_names: set[str] = set()
            for item in companies_in:
                if not isinstance(item, dict):
                    raise ValueError("Each company must be an object.")
                company_id = item.get("id")
                if not isinstance(company_id, str) or not ID_PATTERN.fullmatch(company_id) or company_id in company_ids:
                    raise ValueError("A company ID is invalid or duplicated.")
                name = clean_text(item.get("name"), "Company name", 60, required=True)
                if name.casefold() in company_names:
                    raise ValueError("Company names must be unique in your workspace.")
                company_names.add(name.casefold())
                company_ids.add(company_id)
                description = clean_text(item.get("description"), "Company description", 180)
                raw_color = item.get("color", "#5878f4")
                if not isinstance(raw_color, str) or raw_color not in COLORS:
                    raise ValueError("Choose a valid company colour.")
                color = raw_color
                archived = bool(item.get("archived", False))
                cleaned_companies.append({"id": company_id, "name": name, "description": description, "color": color, "archived": archived})

            cleaned_notes: list[dict[str, Any]] = []
            note_ids: set[str] = set()
            for item in notes_in:
                if not isinstance(item, dict):
                    raise ValueError("Each note must be an object.")
                note_id = item.get("id")
                if not isinstance(note_id, str) or not ID_PATTERN.fullmatch(note_id) or note_id in note_ids:
                    raise ValueError("A note ID is invalid or duplicated.")
                company_id = item.get("companyId")
                if not isinstance(company_id, str) or company_id not in company_ids:
                    raise ValueError("A note must belong to a company in your workspace.")
                title = clean_text(item.get("title"), "Note title", 120, required=True)
                content = clean_text(item.get("content"), "Note content", 3000)
                raw_category = item.get("category", "General")
                if not isinstance(raw_category, str) or raw_category not in CATEGORIES:
                    raise ValueError("Choose a valid note category.")
                category = raw_category
                note_ids.add(note_id)
                converted_task_id = item.get("convertedTaskId")
                if converted_task_id is not None and (not isinstance(converted_task_id, str) or not ID_PATTERN.fullmatch(converted_task_id)):
                    raise ValueError("A linked task reference is invalid.")
                cleaned_notes.append({
                    "id": note_id, "companyId": company_id, "title": title, "content": content,
                    "category": category, "pinned": bool(item.get("pinned", False)),
                    "convertedTaskId": converted_task_id,
                    "convertedAt": item.get("convertedAt") if isinstance(item.get("convertedAt"), str) else None,
                })

            cleaned_tasks: list[dict[str, Any]] = []
            task_ids: set[str] = set()
            source_note_ids: set[str] = set()
            for item in tasks_in:
                if not isinstance(item, dict):
                    raise ValueError("Each task must be an object.")
                task_id = item.get("id")
                if not isinstance(task_id, str) or not ID_PATTERN.fullmatch(task_id) or task_id in task_ids:
                    raise ValueError("A task ID is invalid or duplicated.")
                company_id = item.get("companyId")
                if not isinstance(company_id, str) or company_id not in company_ids:
                    raise ValueError("A task must belong to a company in your workspace.")
                title = clean_text(item.get("title"), "Task title", 120, required=True)
                description = clean_text(item.get("description"), "Task description", 4000)
                due_date = valid_iso_date(item.get("dueDate"), "Due date")
                due_time = valid_iso_time(item.get("dueTime"), "Due time")
                priority = item.get("priority", "medium")
                status = item.get("status", "todo")
                if not isinstance(priority, str) or priority not in PRIORITIES:
                    raise ValueError("Choose a valid task priority.")
                if not isinstance(status, str) or status not in STATUSES:
                    raise ValueError("Choose a valid task status.")
                deleted = bool(item.get("deleted", False))
                source_note_id = item.get("sourceNoteId")
                if source_note_id is not None:
                    if not isinstance(source_note_id, str) or source_note_id not in note_ids:
                        raise ValueError("A task's source note must belong to your workspace.")
                    if source_note_id in source_note_ids:
                        raise ValueError("A note can only be converted into one linked task.")
                    source_note_ids.add(source_note_id)
                task_ids.add(task_id)
                cleaned_tasks.append({
                    "id": task_id, "companyId": company_id, "title": title, "description": description,
                    "dueDate": due_date, "dueTime": due_time, "priority": priority, "status": status,
                    "pinned": bool(item.get("pinned", False)), "deleted": deleted, "sourceNoteId": source_note_id,
                })

            task_by_id = {task["id"]: task for task in cleaned_tasks}
            note_by_id = {note["id"]: note for note in cleaned_notes}
            for task in cleaned_tasks:
                if task["sourceNoteId"]:
                    note = note_by_id[task["sourceNoteId"]]
                    if note["convertedTaskId"] != task["id"]:
                        raise ValueError("The note-to-task link is inconsistent. Refresh and try again.")
            for note in cleaned_notes:
                linked_id = note["convertedTaskId"]
                if linked_id and (linked_id not in task_by_id or task_by_id[linked_id]["sourceNoteId"] != note["id"]):
                    raise ValueError("A note points to a task that is not linked back to it.")

            db = get_db()
            existing_company_ids = {row["id"]: row["owner_id"] for row in db.execute("SELECT id, owner_id FROM companies").fetchall()}
            existing_task_ids = {row["id"]: row["owner_id"] for row in db.execute("SELECT id, owner_id FROM tasks").fetchall()}
            existing_note_ids = {row["id"]: row["owner_id"] for row in db.execute("SELECT id, owner_id FROM notes").fetchall()}
            for incoming, existing, label in [
                (company_ids, existing_company_ids, "company"),
                (task_ids, existing_task_ids, "task"),
                (note_ids, existing_note_ids, "note"),
            ]:
                if any(identifier in existing and existing[identifier] != owner_id for identifier in incoming):
                    raise ValueError(f"A {label} ID is already owned by another account.")

            existing_task_company = {
                row["id"]: row["company_id"]
                for row in db.execute("SELECT id, company_id FROM tasks WHERE owner_id = ?", (owner_id,)).fetchall()
            }
            archived_ids = {company["id"] for company in cleaned_companies if company["archived"]}
            if any(task["companyId"] in archived_ids and task["id"] not in existing_task_company for task in cleaned_tasks):
                raise ValueError("New tasks cannot be created in an archived company. Restore it first.")
            selected_company = body.get("selectedCompany") or "all"
            if not isinstance(selected_company, str) or (selected_company != "all" and selected_company not in company_ids):
                selected_company = "all"
            if selected_company in archived_ids:
                selected_company = "all"

            now = utc_now()
            with db:
                # Remove only this owner's omitted records. Foreign keys cascade only
                # within the same owner/company pair.
                def delete_missing(table: str, ids: set[str]) -> None:
                    if ids:
                        placeholders = ",".join("?" for _ in ids)
                        db.execute(
                            f"DELETE FROM {table} WHERE owner_id = ? AND id NOT IN ({placeholders})",
                            (owner_id, *ids),
                        )
                    else:
                        db.execute(f"DELETE FROM {table} WHERE owner_id = ?", (owner_id,))

                delete_missing("tasks", task_ids)
                delete_missing("notes", note_ids)
                delete_missing("companies", company_ids)

                old_companies = {row["id"]: row for row in db.execute("SELECT * FROM companies WHERE owner_id = ?", (owner_id,)).fetchall()}
                for company in cleaned_companies:
                    old = old_companies.get(company["id"])
                    created_at = old["created_at"] if old else now
                    archived_at = (old["archived_at"] if old and old["archived"] else now) if company["archived"] else None
                    db.execute(
                        """INSERT INTO companies (id, owner_id, name, description, color, archived, created_at, archived_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                           ON CONFLICT(id) DO UPDATE SET name=excluded.name, description=excluded.description,
                           color=excluded.color, archived=excluded.archived, archived_at=excluded.archived_at
                           WHERE companies.owner_id=excluded.owner_id""",
                        (company["id"], owner_id, company["name"], company["description"], company["color"], int(company["archived"]), created_at, archived_at),
                    )

                old_notes = {row["id"]: row for row in db.execute("SELECT * FROM notes WHERE owner_id = ?", (owner_id,)).fetchall()}
                for note in cleaned_notes:
                    old = old_notes.get(note["id"])
                    created_at = old["created_at"] if old else now
                    fields = (note["companyId"], note["title"], note["content"], note["category"], int(note["pinned"]), note["convertedTaskId"], note["convertedAt"])
                    changed = not old or fields != (old["company_id"], old["title"], old["content"], old["category"], old["pinned"], old["converted_task_id"], old["converted_at"])
                    updated_at = now if changed else old["updated_at"]
                    db.execute(
                        """INSERT INTO notes (id, owner_id, company_id, title, content, category, pinned, created_at, updated_at, converted_task_id, converted_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                           ON CONFLICT(id) DO UPDATE SET company_id=excluded.company_id, title=excluded.title,
                           content=excluded.content, category=excluded.category, pinned=excluded.pinned,
                           updated_at=excluded.updated_at, converted_task_id=excluded.converted_task_id,
                           converted_at=excluded.converted_at WHERE notes.owner_id=excluded.owner_id""",
                        (note["id"], owner_id, note["companyId"], note["title"], note["content"], note["category"], int(note["pinned"]), created_at, updated_at, note["convertedTaskId"], note["convertedAt"]),
                    )

                old_tasks = {row["id"]: row for row in db.execute("SELECT * FROM tasks WHERE owner_id = ?", (owner_id,)).fetchall()}
                for task in cleaned_tasks:
                    old = old_tasks.get(task["id"])
                    created_at = old["created_at"] if old else now
                    fields = (task["companyId"], task["title"], task["description"], task["dueDate"], task["dueTime"], task["priority"], task["status"], int(task["pinned"]), int(task["deleted"]), task["sourceNoteId"])
                    changed = not old or fields != (old["company_id"], old["title"], old["description"], old["due_date"], old["due_time"], old["priority"], old["status"], old["pinned"], old["deleted"], old["source_note_id"])
                    updated_at = now if changed else old["updated_at"]
                    db.execute(
                        """INSERT INTO tasks (id, owner_id, company_id, title, description, due_date, due_time, priority, status, pinned, deleted, source_note_id, created_at, updated_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                           ON CONFLICT(id) DO UPDATE SET company_id=excluded.company_id, title=excluded.title,
                           description=excluded.description, due_date=excluded.due_date, due_time=excluded.due_time,
                           priority=excluded.priority, status=excluded.status, pinned=excluded.pinned,
                           deleted=excluded.deleted, source_note_id=excluded.source_note_id, updated_at=excluded.updated_at
                           WHERE tasks.owner_id=excluded.owner_id""",
                        (task["id"], owner_id, task["companyId"], task["title"], task["description"], task["dueDate"], task["dueTime"], task["priority"], task["status"], int(task["pinned"]), int(task["deleted"]), task["sourceNoteId"], created_at, updated_at),
                    )
                db.execute(
                    "UPDATE users SET display_name = ?, timezone = ?, selected_company = ? WHERE id = ?",
                    (display_name, timezone_name, selected_company, owner_id),
                )
            return jsonify({"ok": True, "savedAt": now})
        except ValueError as exc:
            return api_error(str(exc), 400, "invalid_workspace")
        except sqlite3.IntegrityError:
            return api_error("Workspace data conflicts with an existing record. Refresh and try again.", 409, "workspace_conflict")

    @app.post("/api/demo/reset")
    @require_owner
    def reset_demo_data():
        owner_id = int(g.owner["id"])
        db = get_db()
        user = db.execute("SELECT timezone FROM users WHERE id = ?", (owner_id,)).fetchone()
        with db:
            db.execute("DELETE FROM tasks WHERE owner_id = ?", (owner_id,))
            db.execute("DELETE FROM notes WHERE owner_id = ?", (owner_id,))
            db.execute("DELETE FROM companies WHERE owner_id = ?", (owner_id,))
            seed_sample_data(db, owner_id, user["timezone"])
        return jsonify({"ok": True})

    @app.get("/api/export")
    @require_owner
    def export_workspace():
        payload = user_state(int(g.owner["id"]))
        return jsonify({"exportedAt": utc_now(), "user": payload["user"], "state": payload["state"]})

    @app.errorhandler(413)
    def payload_too_large(_error):
        return api_error("Request is too large.", 413, "payload_too_large")

    @app.errorhandler(500)
    def internal_error(_error):
        app.logger.exception("Unhandled server error")
        if request.path.startswith("/api/"):
            return api_error("Unexpected server error. Please try again.", 500, "server_error")
        return "Unexpected server error", 500

    with app.app_context():
        init_db()
    return app


app = create_app()

if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "4173"))
    app.run(host=host, port=port, debug=os.environ.get("FLASK_DEBUG", "0") == "1")
