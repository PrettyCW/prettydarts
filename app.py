"""PrettyDarts v0.1.0 foundation."""
import hashlib
import json
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from html import escape
from pathlib import Path
from threading import BoundedSemaphore
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from live import MIGRATION, install as install_live
import linked
import seasons
import competitions
from history import MIGRATION as HISTORY_MIGRATION, install as install_history
from analytics import install as install_analytics
from practice import MIGRATION as PRACTICE_MIGRATION, install as install_practice
from modes import install as install_modes
from activity import install as install_activity
from community import MIGRATION as COMMUNITY_MIGRATION, install as install_community

PASSWORDS = PasswordHasher()
AUTH_SLOTS = BoundedSemaphore(2)

def password_hash(password):
    with AUTH_SLOTS:
        return PASSWORDS.hash(password)

def password_verify(encoded, password):
    with AUTH_SLOTS:
        return PASSWORDS.verify(encoded, password)
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))
SESSION = "prettydarts_session"
CSRF = "prettydarts_csrf"
TTL = 7 * 86400
SCHEMA = (
    """CREATE TABLE accounts (
       id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
       password_hash TEXT NOT NULL, display_name TEXT NOT NULL,
       timezone TEXT NOT NULL DEFAULT 'UTC', scoring_mode TEXT NOT NULL DEFAULT 'dart'
       CHECK(scoring_mode IN ('dart','total')), public_profile INTEGER NOT NULL DEFAULT 0
       CHECK(public_profile IN (0,1)), created_at INTEGER NOT NULL)""",
    """CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, account_id INTEGER NOT NULL
       REFERENCES accounts(id) ON DELETE CASCADE, csrf TEXT NOT NULL, expires_at INTEGER NOT NULL)""",
    "CREATE INDEX sessions_expiry ON sessions(expires_at)",
    "CREATE TABLE auth_limits (key TEXT PRIMARY KEY, attempts INTEGER NOT NULL, window_start INTEGER NOT NULL)",
    """CREATE TABLE matches (id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES accounts(id),
       game_mode TEXT NOT NULL, rule_version INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL)""",
    "CREATE INDEX matches_owner ON matches(owner_id,id)"
)


# One-time, owner-approved (2026-12-15) clearing of play history so every single has a
# recorded side. Accounts, sessions, friends, blocks, reports and competition/season
# setup stay. application_id marks the database as done, so it never runs twice.
HISTORY_RESET = 1
HISTORY_RESET_TABLES = (
    "competition_results", "competition_standings", "competition_runs",
    "rating_settlements", "season_standings", "rating_runs", "season_candidates",
    "linked_events", "linked_matches", "corrections", "match_actions", "visits", "matches",
    "practice_actions", "practice_events", "practice_attempts",
)


def reset_history_once(c):
    if c.execute("PRAGMA application_id").fetchone()[0] >= HISTORY_RESET:
        return
    c.execute("UPDATE competition_fixtures SET match_id=NULL WHERE match_id IS NOT NULL")
    removed = {t: c.execute(f"DELETE FROM {t}").rowcount for t in HISTORY_RESET_TABLES}
    c.execute(f"PRAGMA application_id={HISTORY_RESET}")
    accounts = c.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
    print(f"HISTORY_RESET: kept {accounts} accounts; removed "
          f"{removed['matches']} matches, {removed['practice_attempts']} practice attempts", flush=True)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_app(db_path=None, base_path=None, secure=None):
    db_path = Path(db_path or os.getenv("PRETTYDARTS_DB", "data/prettydarts.sqlite3"))
    prefix = os.getenv("PRETTYDARTS_BASE_PATH", "/prettydarts") if base_path is None else base_path
    if prefix and not re.fullmatch(r"(?:/[A-Za-z0-9_-]+)+", prefix):
        raise ValueError("Invalid base path")
    secure = os.getenv("PRETTYDARTS_SECURE_COOKIES", "1") != "0" if secure is None else secure
    cookie_path = prefix or "/"

    @contextmanager
    def db():
        conn = sqlite3.connect(db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @asynccontextmanager
    async def lifespan(_app):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with db() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("BEGIN IMMEDIATE")
            version = c.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for sql in SCHEMA:
                    c.execute(sql)
                c.execute("PRAGMA user_version=1")
                version = 1
            if version == 1:
                for sql in MIGRATION:
                    c.execute(sql)
                c.execute("PRAGMA user_version=2")
                version = 2
            if version == 2:
                for sql in HISTORY_MIGRATION:
                    c.execute(sql)
                c.execute("PRAGMA user_version=3")
                version = 3
            if version == 3:
                for sql in PRACTICE_MIGRATION:
                    c.execute(sql)
                c.execute("PRAGMA user_version=4")
                version = 4
            if version == 4:
                for sql in COMMUNITY_MIGRATION:
                    c.execute(sql)
                c.execute("PRAGMA user_version=5")
                version=5
            if version == 5:
                for table in ("matches","practice_attempts"):
                    c.execute(f"ALTER TABLE {table} ADD COLUMN dart_type TEXT NOT NULL DEFAULT 'unspecified' CHECK(dart_type IN ('unspecified','bar','metal'))")
                c.execute("CREATE INDEX match_equipment ON matches(owner_id,dart_type,game_mode,status)")
                c.execute("CREATE INDEX practice_equipment ON practice_attempts(owner_id,dart_type,drill,version)")
                c.execute("PRAGMA user_version=6")
                version=6
            if version==6:
                for sql in linked.MIGRATION:c.execute(sql)
                c.execute("PRAGMA user_version=7")
                version=7
            if version==7:
                for sql in seasons.MIGRATION:c.execute(sql)
                c.execute("PRAGMA user_version=8")
                version=8
            if version==8:
                for sql in competitions.MIGRATION:c.execute(sql)
                c.execute("PRAGMA user_version=9")
                version=9
            if version==9:
                c.execute("CREATE INDEX mode_career_order ON matches(owner_id,game_mode,status,rule_version,coalesce(played_at,created_at),id)")
                c.execute("CREATE INDEX ranked_match_scope ON matches(owner_id,game_mode,status,source,rule_version)")
                c.execute("CREATE INDEX ranked_practice_scope ON practice_attempts(owner_id,drill,version,status,config_json,dart_type)")
                c.execute("CREATE INDEX linked_pair_scope ON linked_matches(host_id,guest_id,consent,disputed,match_id)")
                c.execute("CREATE INDEX competition_member_account ON competition_members(account_id,competition_id)")
                c.execute("CREATE INDEX competition_fixture_a ON competition_fixtures(competition_id,slot_a,id)")
                c.execute("CREATE INDEX competition_fixture_b ON competition_fixtures(competition_id,slot_b,id)")
                c.execute("CREATE INDEX rating_history_host ON rating_settlements(season_id,generation,host_id,sequence DESC)")
                c.execute("CREATE INDEX rating_history_guest ON rating_settlements(season_id,generation,guest_id,sequence DESC)")
                c.execute("CREATE INDEX season_standing_rank ON season_standings(season_id,generation,rating DESC,account_id)")
                c.execute("CREATE INDEX competition_standing_rank ON competition_standings(competition_id,generation,placement,account_id)")
                c.execute("CREATE INDEX public_account_order ON accounts(public_profile,id)")
                c.execute("PRAGMA user_version=10")
            elif version != 10:
                raise RuntimeError("Unsupported database schema")
            if os.getenv("RAILWAY_PROJECT_ID") == "bc82c2d8-7a88-48c9-9c77-e7f22a6b8c13":
                reset_history_once(c)
        yield

    root = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    site = FastAPI(docs_url=None, redoc_url=None, openapi_url=None) if prefix else root
    assets = Path(__file__).parent / "static"
    versions = {"/static/"+p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in assets.iterdir() if p.is_file()}
    site.mount("/static", StaticFiles(directory=assets), name="static")
    root.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=4)

    def url(path):
        return prefix + path + ("?v="+versions[path] if path in versions else "")

    def cookie(response, name, value, age):
        response.set_cookie(name, value, max_age=age, path=cookie_path,
                            secure=secure, httponly=True, samesite="lax")

    def session(request):
        raw = request.cookies.get(SESSION, "")
        if not raw or len(raw) > 128:
            return None
        with db() as c:
            return c.execute("""SELECT a.*, s.csrf, s.expires_at FROM accounts a
                JOIN sessions s ON a.id=s.account_id WHERE s.token_hash=? AND s.expires_at>?""",
                (digest(raw), int(time.time()))).fetchone()

    def require(request):
        account = session(request)
        if account is None:
            raise HTTPException(401, "Sign in required")
        return account

    def csrf_check(request, submitted, account=None):
        expected = account["csrf"] if account is not None else request.cookies.get(CSRF, "")
        if not expected or not submitted or not hmac.compare_digest(expected.encode(), submitted.encode()):
            raise HTTPException(403, "Invalid CSRF token")
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "Cross-site request")

    def throttle(request, username, action):
        now = int(time.time())
        ip = request.client.host if request.client else "unknown"
        # Per-username limits are scoped to the caller's address so strangers cannot lock the owner out;
        # a much higher account-wide cap still stops a distributed guessing run.
        keys = [(action + ":ip:" + ip, 50), (action + ":user:" + username.lower() + ":" + ip, 8),
                (action + ":user:" + username.lower(), 200)]
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("DELETE FROM auth_limits WHERE window_start<=?", (now - 600,))
            for key, limit in keys:
                row = c.execute("SELECT attempts FROM auth_limits WHERE key=?", (key,)).fetchone()
                if row and row["attempts"] >= limit:
                    raise HTTPException(429, "Too many attempts; try again later")
            for key, _ in keys:
                c.execute("""INSERT INTO auth_limits VALUES(?,1,?)
                    ON CONFLICT(key) DO UPDATE SET attempts=attempts+1""", (key, now))

    def redirect(path):
        return RedirectResponse(url(path), status_code=303)

    def page(title, body, account=None):
        links = " ".join(f'<a class="nav-link {"active" if title==label else ""}" href="{url(p)}">{label}</a>' for p, label in
                         [("/", "Home"), ("/play", "Play"), ("/practice", "Practice"),
                          ("/stats", "Stats"), ("/more", "More")])
        auth = (f'<form method="post" action="{url("/logout")}"><input type="hidden" name="csrf" value="{account["csrf"]}"><button>Sign out</button></form>'
                if account else f'<a href="{url("/login")}">Sign in</a> · <a href="{url("/register")}">Register</a>')
        script = (f'<script src="{url("/static/app.js")}" data-base="{url("")}" data-csrf="{account["csrf"]}" data-zone="{escape(account["timezone"], quote=True)}" defer></script>'
                  if account else "")
        return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#0e0c11"><link rel="manifest" href="{url('/static/manifest.webmanifest')}"><link rel="apple-touch-icon" href="{url('/static/icon-180.png')}"><title>{escape(title)} · PrettyDarts</title>
<link rel="stylesheet" href="{url('/static/site.css')}"></head><body><div class="top-glow"></div><header class="site-header"><div class="container header-inner"><a class="logo" href="{url("/")}"><span class="logo-mark">PD</span><span><span class="logo-name">Pretty<span>Darts</span></span><span class="logo-sub">DARTS ANALYTICS</span></span></a><nav class="header-nav" aria-label="Main navigation">{links}</nav><div class="header-right">{auth}</div></div></header>
<main class="container"><div class="eyebrow">PrettyDarts</div><h1>{escape(title)}</h1>{body}</main>{script}</body></html>""")

    @site.exception_handler(StarletteHTTPException)
    async def friendly_error(request: Request, exc: StarletteHTTPException):
        path = request.url.path[len(prefix):]
        if path.startswith("/api/") or "text/html" not in request.headers.get("accept", ""):
            return await http_exception_handler(request, exc)
        message = {"Invalid credentials": "Wrong username or password.", "Not Found": "That page does not exist.",
                   "Invalid CSRF token": "This page expired. Go back, reload it and try again."}.get(exc.detail, str(exc.detail))
        retry = path if path in ("/login", "/register", "/settings") else "/"
        label = "Go home" if retry == "/" else "Try again"
        response = page("Sorry", f'<p>{escape(message)}</p><p><a class="btn-primary" href="{url(retry)}">{label}</a></p>', session(request))
        response.status_code = exc.status_code
        return response

    def auth_form(kind, request):
        if session(request):
            return redirect("/")
        token = secrets.token_urlsafe(32)
        label = "Register" if kind == "register" else "Sign in"
        extra = '<label>Display name<input name="display_name" maxlength="50" required></label>' if kind == "register" else ""
        autocomplete = "new-password" if kind == "register" else "current-password"
        response = page(label, f'<form method="post" action="{url("/"+kind)}"><input type="hidden" name="csrf" value="{token}"><label>Username<input name="username" maxlength="32" autocomplete="username" required></label>{extra}<label>Password<input type="password" name="password" maxlength="128" autocomplete="{autocomplete}" required></label><button>{label}</button></form>')
        cookie(response, CSRF, token, 1800)
        return response

    def login_response(request, account_id):
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = int(time.time())
        with db() as c:
            c.execute("DELETE FROM sessions WHERE expires_at<=? OR token_hash=?", (now, digest(request.cookies.get(SESSION, ""))))
            c.execute("INSERT INTO sessions VALUES(?,?,?,?)", (digest(token), account_id, csrf, now+TTL))
        response = redirect("/")
        cookie(response, SESSION, token, TTL)
        response.delete_cookie(CSRF, path=cookie_path, secure=secure, httponly=True, samesite="lax")
        return response

    def startup_ready():
        marker=os.getenv("PRETTYDARTS_STARTUP_READY")
        return not marker or Path(marker).is_file()

    @root.get("/health/live")
    def liveness():
        with db() as c:
            version=c.execute("PRAGMA user_version").fetchone()[0]
        return {"status":"ok","schema":version}

    @root.get("/health")
    def health():
        with db() as c:
            version = c.execute("PRAGMA user_version").fetchone()[0]
        result={"status":"ok","version":"0.1.0","schema":version}
        # Backup degradation is distinct from HTTP liveness; no paths, keys or credentials.
        marker=os.getenv("PRETTYDARTS_BACKUP_STATUS")
        if marker:
            try:
                state=json.loads(Path(marker).read_text())
                last=state.get("last_success")
                result["backup"]={"status":state["status"],"last_success":last,"stale":last is None or int(time.time())-last>86400+3600}
            except (OSError,ValueError,KeyError,TypeError):
                result["backup"]={"status":"unknown","last_success":None,"stale":True}
        if not startup_ready():
            result["status"]="starting"
            return JSONResponse(result,status_code=503)
        return result

    if prefix:
        site.add_api_route("/health", health, methods=["GET"])

    @site.get("/")
    def home(request: Request):
        a = session(request)
        if not a:
            return page("Home", f'<p>Track your darts, practice and progress.</p><div class="home-actions"><a class="btn-primary" href="{url("/login")}">Sign in</a></div>', a)
        body = (f'<p>Welcome, {escape(a["display_name"])}.</p><div class="home-actions"><a class="btn-primary" href="{url("/games?game=count_up&quick=1")}">Start Count Up</a><a class="btn-primary" href="{url("/play?quick=1")}">Start 501</a></div>'
                f'<div class="quick-choices"><a href="{url("/play")}">Other games</a><a href="{url("/practice")}">Practice</a><a href="{url("/stats")}">Stats</a></div>'
                f'<div id="home" data-base="{url("")}" data-timezone="{escape(a["timezone"],quote=True)}"></div>'
                f'<script src="{url("/static/board.js")}" defer></script><script src="{url("/static/home.js")}" defer></script>')
        return page("Home", body, a)

    @site.get("/register")
    def registration(request: Request):
        return auth_form("register", request)

    @site.get("/login")
    def signin(request: Request):
        return auth_form("login", request)

    @site.post("/register")
    def register(request: Request, username: str = Form(...), display_name: str = Form(...),
                 password: str = Form(...), csrf: str = Form(...)):
        csrf_check(request, csrf)
        username, display_name = username.strip().lower(), display_name.strip()
        if not re.fullmatch(r"[a-z0-9_]{3,32}", username) or not 1 <= len(display_name) <= 50 or not 1 <= len(password) <= 128:
            raise HTTPException(422, "Username: 3–32 letters/numbers/underscores; password: 1–128 characters; display name required")
        throttle(request, username, "register")
        encoded = password_hash(password)
        try:
            with db() as c:
                cur = c.execute("INSERT INTO accounts(username,password_hash,display_name,created_at) VALUES(?,?,?,?)",
                                (username, encoded, display_name, int(time.time())))
                account_id = cur.lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Username unavailable")
        return login_response(request, account_id)

    @site.post("/login")
    def login(request: Request, username: str = Form(...), password: str = Form(...), csrf: str = Form(...)):
        csrf_check(request, csrf)
        username = username.strip().lower()
        if not re.fullmatch(r"[a-z0-9_]{3,32}", username) or len(password)>128:
            raise HTTPException(401, "Invalid credentials")
        throttle(request, username, "login")
        with db() as c:
            a = c.execute("SELECT * FROM accounts WHERE username=?", (username,)).fetchone()
        try:
            valid = password_verify(a["password_hash"] if a else DUMMY_HASH, password)
        except VerificationError:
            valid = False
        if not a or not valid:
            raise HTTPException(401, "Invalid credentials")
        if PASSWORDS.check_needs_rehash(a["password_hash"]):
            with db() as c:
                c.execute("UPDATE accounts SET password_hash=? WHERE id=? AND password_hash=?",
                          (password_hash(password), a["id"], a["password_hash"]))
        return login_response(request, a["id"])

    @site.post("/logout")
    def logout(request: Request, csrf: str = Form(...)):
        a = require(request)
        csrf_check(request, csrf, a)
        with db() as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (digest(request.cookies[SESSION]),))
        response = redirect("/")
        response.delete_cookie(SESSION, path=cookie_path, secure=secure, httponly=True, samesite="lax")
        return response

    @site.get("/api/me")
    def me(request: Request):
        a = require(request)
        return {key: a[key] for key in ("id","username","display_name","timezone","scoring_mode","public_profile")}

    @site.get("/settings")
    def settings(request: Request):
        a = session(request)
        if not a:
            return redirect("/login")
        selected = lambda value: "selected" if a["scoring_mode"] == value else ""
        return page("Settings", f'<form method="post" action="{url("/settings")}"><input type="hidden" name="csrf" value="{a["csrf"]}"><label>Display name<input name="display_name" maxlength="50" value="{escape(a["display_name"], quote=True)}" required></label><label>Timezone<input name="timezone" value="{escape(a["timezone"], quote=True)}" required></label><label>Scoring preference<select name="scoring_mode"><option value="dart" {selected("dart")}>Individual darts</option><option value="total" {selected("total")}>Visit total</option></select></label><button>Save</button></form><p>Profiles are private by default. Manage sharing and leaderboard participation in More.</p><h2>Change password</h2><form method="post" action="{url("/settings/password")}"><input type="hidden" name="csrf" value="{a["csrf"]}"><label>Current password<input type="password" name="current_password" maxlength="128" autocomplete="current-password" required></label><label>New password<input type="password" name="new_password" maxlength="128" autocomplete="new-password" required></label><button>Change password</button></form><h2>Your data</h2><p><a class="btn-link" href="{url("/api/account/export")}" download>Download everything (JSON)</a></p>', a)

    @site.post("/settings")
    def save_settings(request: Request, display_name: str = Form(...), timezone: str = Form(...),
                      scoring_mode: str = Form(...), csrf: str = Form(...)):
        a = require(request)
        csrf_check(request, csrf, a)
        display_name = display_name.strip()
        if not 1 <= len(display_name)<=50 or scoring_mode not in ("dart","total") or len(timezone)>100:
            raise HTTPException(422, "Invalid settings")
        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(422, "Invalid timezone")
        with db() as c:
            c.execute("UPDATE accounts SET display_name=?,timezone=?,scoring_mode=? WHERE id=?",
                      (display_name, timezone, scoring_mode, a["id"]))
        return redirect("/settings")

    @site.post("/settings/password")
    def change_password(request: Request, current_password: str = Form(...), new_password: str = Form(...), csrf: str = Form(...)):
        a = require(request)
        csrf_check(request, csrf, a)
        if not 1 <= len(new_password) <= 128 or len(current_password) > 128:
            raise HTTPException(422, "Password: 1–128 characters")
        throttle(request, a["username"], "password")
        try:
            valid = password_verify(a["password_hash"], current_password)
        except VerificationError:
            valid = False
        if not valid:
            raise HTTPException(401, "Current password is wrong")
        with db() as c:
            c.execute("UPDATE accounts SET password_hash=? WHERE id=?", (password_hash(new_password), a["id"]))
            # sign out every other device; keep this one
            c.execute("DELETE FROM sessions WHERE account_id=? AND token_hash!=?", (a["id"], digest(request.cookies[SESSION])))
        return redirect("/settings")

    @site.get("/api/account/export")
    def account_export(request: Request):
        a = require(request)
        with db() as c:
            c.execute("BEGIN")
            rows = lambda sql: [dict(r) for r in c.execute(sql, (a["id"],)).fetchall()]
            data = {"schema_version": 1, "exported_at": int(time.time()),
                    "account": {k: a[k] for k in ("username", "display_name", "timezone", "scoring_mode", "public_profile", "created_at")},
                    "matches": rows("SELECT * FROM matches WHERE owner_id=? ORDER BY id"),
                    "visits": rows("SELECT v.* FROM visits v JOIN matches m ON m.id=v.match_id WHERE m.owner_id=? ORDER BY v.id"),
                    "corrections": rows("SELECT x.* FROM corrections x JOIN matches m ON m.id=x.match_id WHERE m.owner_id=? ORDER BY x.id"),
                    "practice_attempts": rows("SELECT * FROM practice_attempts WHERE owner_id=? ORDER BY id"),
                    "practice_events": rows("SELECT e.* FROM practice_events e JOIN practice_attempts p ON p.id=e.attempt_id WHERE p.owner_id=? ORDER BY e.id")}
        return Response(json.dumps(data, separators=(",", ":")), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="prettydarts-export.json"'})

    install_live(site, db, require, csrf_check)
    install_history(site, db, require, csrf_check)
    install_analytics(site, db, require)
    install_practice(site, db, require, csrf_check)
    install_modes(site, db, require, csrf_check)
    install_community(site, db, require, csrf_check)
    linked.install(site, db, require, csrf_check)
    seasons.install(site, db, require, csrf_check)
    competitions.install(site, db, require, csrf_check)
    install_activity(site, db, require)

    @site.get("/play")
    def play(request: Request):
        a = session(request)
        if not a:
            return redirect("/login")
        body = f'<div id="play" data-base="{url("")}" data-csrf="{a["csrf"]}" data-mode="{a["scoring_mode"]}" data-account="{a["id"]}"><p>Loading scoring…</p></div><script src="{url("/static/board.js")}" defer></script><script src="{url("/static/dartpad.js")}" defer></script><script src="{url("/static/render.js")}" defer></script><script src="{url("/static/setup.js")}" defer></script><script src="{url("/static/play.js")}" defer></script>'
        return page("Play",f'<div class="quick-choices"><a class="selected" href="{url("/play")}">X01</a><a href="{url("/games?game=count_up")}">Count Up</a><a href="{url("/games?game=cricket")}">Cricket</a><a href="{url("/games?game=clock")}">Around the Clock</a><a href="{url("/games?game=cutthroat")}">Cutthroat</a></div>'+body,a)

    @site.get("/history")
    def history(request: Request):
        return redirect("/stats?tab=history")

    @site.get("/stats")
    def stats(request: Request):
        a=session(request)
        if not a:
            return redirect("/login")
        body=f'<div id="stats-hub" data-base="{url("")}" data-account="{a["id"]}" data-csrf="{a["csrf"]}" data-timezone="{escape(a["timezone"],quote=True)}"><p>Loading statistics…</p></div><script src="{url("/static/board.js")}" defer></script><script src="{url("/static/history.js")}" defer></script><script src="{url("/static/charts.js")}" defer></script><script src="{url("/static/stats.js")}" defer></script><script src="{url("/static/hub.js")}" defer></script>'
        return page("Stats",body,a)

    @site.post("/api/timezone")
    def device_timezone(request: Request, body: dict):
        a = require(request)
        csrf_check(request, request.headers.get("x-csrf-token", ""), a)
        zone = body.get("timezone")
        try:
            if not isinstance(zone, str) or len(zone) > 100:
                raise ValueError
            ZoneInfo(zone)
        except Exception:
            raise HTTPException(422, "Invalid timezone")
        with db() as c:
            # Only fills the default; a zone chosen in Settings is left alone.
            c.execute("UPDATE accounts SET timezone=? WHERE id=? AND timezone='UTC'", (zone, a["id"]))
        return {"ok": True}

    @site.get("/practice")
    def practice(request: Request):
        a=session(request)
        if not a:
            return redirect("/login")
        body=f'<div id="practice" data-account="{a["id"]}" data-base="{url("")}" data-csrf="{a["csrf"]}" data-mode="{a["scoring_mode"]}"></div><script src="{url("/static/board.js")}" defer></script><script src="{url("/static/dartpad.js")}" defer></script><script src="{url("/static/render.js")}" defer></script><script src="{url("/static/setup.js")}" defer></script><script src="{url("/static/practice.js")}" defer></script>'
        return page("Practice",body,a)

    @site.get("/games")
    def games(request: Request):
        if "stats" in request.query_params:
            return redirect("/stats?game=count_up")
        a=session(request)
        if not a:
            return redirect("/login")
        body=f'<div class="quick-choices"><a href="{url("/play")}">X01</a><a href="{url("/games?game=count_up")}">Count Up</a><a href="{url("/games?game=cricket")}">Cricket</a><a href="{url("/games?game=clock")}">Around the Clock</a><a href="{url("/games?game=cutthroat")}">Cutthroat</a></div><div id="games" data-account="{a["id"]}" data-base="{url("")}" data-csrf="{a["csrf"]}" data-mode="{a["scoring_mode"]}"></div><script src="{url("/static/board.js")}" defer></script><script src="{url("/static/dartpad.js")}" defer></script><script src="{url("/static/render.js")}" defer></script><script src="{url("/static/setup.js")}" defer></script><script src="{url("/static/games.js")}" defer></script>'
        return page("Play",body,a)

    @site.get("/more")
    def more(request: Request):
        a=session(request)
        if not a:
            return redirect("/login")
        body=f'<p><a href="{url("/settings")}">Account settings</a></p><div id="community" data-base="{url("")}" data-csrf="{a["csrf"]}" data-account="{a["id"]}"></div><form method="post" action="{url("/logout")}"><input type="hidden" name="csrf" value="{a["csrf"]}"><button>Sign out</button></form><script src="{url("/static/board.js")}" defer></script><script src="{url("/static/charts.js")}" defer></script><script src="{url("/static/community.js")}" defer></script>'
        return page("More",body,a)

    @root.middleware("http")
    async def security_headers(request, call_next):
        if not startup_ready() and request.url.path not in ("/health/live","/health",prefix+"/health"):
            response=JSONResponse({"detail":"Startup backup verification pending"},status_code=503)
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Content-Security-Policy"] = "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        path = request.url.path
        asset = path[len(prefix):] if prefix and path.startswith(prefix+"/") else path if not prefix else ""
        if asset in versions and response.status_code in (200, 304, 206):
            response.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if request.query_params.get("v")==versions[asset] else "public, max-age=0, must-revalidate")
        else:
            response.headers["Cache-Control"] = "no-store"
        return response

    if prefix:
        root.mount(prefix, site)
        @root.get("/")
        @root.get(prefix)
        def canonical():
            return redirect("/")
    return root


app = create_app()
