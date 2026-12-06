from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiohttp import web

log = logging.getLogger("yeondu.dashboard")
BASE_DIR = Path(__file__).resolve().parent
DASHBOARD_DIR = BASE_DIR / "dashboard"
SESSION_COOKIE = "yeondu_session"
SESSION_TTL = 12 * 60 * 60


def _json_error(message: str, status: int = 400) -> web.Response:
    return web.json_response({"ok": False, "error": message}, status=status)


def create_dashboard_app(bot: Any, db: Any) -> web.Application:
    password = os.getenv("DASHBOARD_PASSWORD", "")
    if not password or len(password) < 12:
        raise RuntimeError(
            "DASHBOARD_PASSWORD must be set to a private password of at least 12 characters."
        )

    sessions: dict[str, dict[str, Any]] = {}
    login_attempts: dict[str, list[float]] = {}

    @web.middleware
    async def security_headers(request: web.Request, handler):
        response = await handler(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        nonce = request.get("csp_nonce")
        script_policy = f"'self' 'nonce-{nonce}'" if nonce else "'self'"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            f"script-src {script_policy}; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    app = web.Application(middlewares=[security_headers], client_max_size=64 * 1024)
    app["sessions"] = sessions

    def session_for(request: web.Request) -> dict[str, Any] | None:
        sid = request.cookies.get(SESSION_COOKIE)
        if not sid:
            return None
        session = sessions.get(sid)
        if not session:
            return None
        if session["expires"] < time.time():
            sessions.pop(sid, None)
            return None
        return session

    def require_session(request: web.Request) -> dict[str, Any] | None:
        return session_for(request)

    def check_csrf(request: web.Request, session: dict[str, Any]) -> bool:
        supplied = request.headers.get("X-CSRF-Token", "")
        return bool(supplied) and hmac.compare_digest(supplied, session["csrf"])

    def guild_or_none(guild_id: Any):
        try:
            parsed = int(guild_id)
        except (TypeError, ValueError):
            return None
        return bot.get_guild(parsed)

    def user_label(guild: Any, user_id: int) -> str:
        member = guild.get_member(user_id)
        if member:
            return member.display_name
        user = bot.get_user(user_id)
        return user.name if user else f"사용자 {user_id}"

    async def root(request: web.Request) -> web.Response:
        raise web.HTTPFound("/dashboard")

    def render_page(template_name: str, *, nonce: str | None = None, csrf: str = "") -> str:
        html = (DASHBOARD_DIR / template_name).read_text(encoding="utf-8")
        css = (DASHBOARD_DIR / "style.css").read_text(encoding="utf-8")
        avatar = (DASHBOARD_DIR / "yeondu_avatar.png").read_bytes()
        import base64
        avatar_uri = "data:image/png;base64," + base64.b64encode(avatar).decode("ascii")
        html = html.replace('<link rel="stylesheet" href="/static/style.css">', f"<style>\n{css}\n</style>")
        html = html.replace('src="/static/yeondu_avatar.png"', f'src="{avatar_uri}"')
        if template_name == "index.html":
            js = (DASHBOARD_DIR / "app.js").read_text(encoding="utf-8")
            html = html.replace('<script src="/static/app.js" defer></script>', f'<script nonce="{nonce}">\n{js}\n</script>')
            html = html.replace("__CSRF_TOKEN__", csrf)
        return html

    async def login_page(request: web.Request) -> web.Response:
        if session_for(request):
            raise web.HTTPFound("/dashboard")
        html = render_page("login.html")
        return web.Response(text=html, content_type="text/html")

    async def login(request: web.Request) -> web.Response:
        ip = request.remote or "unknown"
        now = time.time()
        recent = [stamp for stamp in login_attempts.get(ip, []) if now - stamp < 600]
        login_attempts[ip] = recent
        if len(recent) >= 8:
            return web.Response(
                text="로그인 시도가 너무 많아. 10분 후 다시 시도해 줘.",
                status=429,
                content_type="text/plain",
            )

        form = await request.post()
        supplied = str(form.get("password", ""))
        if not hmac.compare_digest(supplied.encode("utf-8"), password.encode("utf-8")):
            recent.append(now)
            login_attempts[ip] = recent
            return web.Response(
                text="비밀번호가 맞지 않아. <a href='/login'>다시 시도</a>",
                status=401,
                content_type="text/html",
            )

        login_attempts.pop(ip, None)
        sid = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        sessions[sid] = {"csrf": csrf, "expires": now + SESSION_TTL}
        response = web.HTTPFound("/dashboard")
        response.set_cookie(
            SESSION_COOKIE,
            sid,
            max_age=SESSION_TTL,
            httponly=True,
            secure=os.getenv("COOKIE_SECURE", "true").lower() != "false",
            samesite="Strict",
            path="/",
        )
        raise response

    async def dashboard_page(request: web.Request) -> web.Response:
        session = require_session(request)
        if not session:
            raise web.HTTPFound("/login")
        nonce = secrets.token_urlsafe(18)
        request["csp_nonce"] = nonce
        html = render_page("index.html", nonce=nonce, csrf=session["csrf"])
        return web.Response(text=html, content_type="text/html")

    async def logout(request: web.Request) -> web.Response:
        session = require_session(request)
        if not session:
            raise web.HTTPFound("/login")
        form = await request.post()
        supplied_csrf = str(form.get("csrf", ""))
        if not supplied_csrf or not hmac.compare_digest(supplied_csrf, session["csrf"]):
            return _json_error("요청 검증에 실패했어. 페이지를 새로고침해 줘.", 403)
        sid = request.cookies.get(SESSION_COOKIE)
        if sid:
            sessions.pop(sid, None)
        response = web.HTTPFound("/login")
        response.del_cookie(SESSION_COOKIE, path="/")
        raise response

    async def api_servers(request: web.Request) -> web.Response:
        if not require_session(request):
            return _json_error("로그인이 필요해.", 401)
        servers = []
        for guild in sorted(bot.guilds, key=lambda item: item.name.casefold()):
            servers.append(
                {
                    "id": str(guild.id),
                    "name": guild.name,
                    "member_count": guild.member_count or 0,
                    "icon": guild.icon.url if guild.icon else None,
                }
            )
        return web.json_response({"ok": True, "servers": servers, "bot_ready": bot.is_ready()})

    async def api_overview(request: web.Request) -> web.Response:
        if not require_session(request):
            return _json_error("로그인이 필요해.", 401)
        guild = guild_or_none(request.query.get("guild_id"))
        if guild is None:
            return _json_error("연두가 참여 중인 서버를 선택해 줘.", 404)

        setting = db.execute(
            "SELECT * FROM guild_settings WHERE guild_id = ?", (guild.id,)
        ).fetchone()
        enabled = bool(setting["filter_enabled"]) if setting else True
        welcome_id = setting["welcome_channel_id"] if setting else None
        log_id = setting["log_channel_id"] if setting else None

        totals = db.execute(
            "SELECT COALESCE(SUM(message_count),0) AS messages, "
            "COALESCE(SUM(match_count),0) AS matches, COUNT(*) AS users "
            "FROM filter_counts WHERE guild_id = ?",
            (guild.id,),
        ).fetchone()

        top_rows = db.execute(
            "SELECT user_id, message_count, match_count FROM filter_counts "
            "WHERE guild_id = ? ORDER BY match_count DESC, message_count DESC LIMIT 10",
            (guild.id,),
        ).fetchall()
        top_users = [
            {
                "user_id": str(row["user_id"]),
                "name": user_label(guild, row["user_id"]),
                "messages": row["message_count"],
                "matches": row["match_count"],
            }
            for row in top_rows
        ]

        term_rows = db.execute(
            "SELECT ft.term, COALESCE(fc.hit_count, 0) AS hits "
            "FROM filter_terms ft LEFT JOIN filter_term_counts fc "
            "ON fc.guild_id = ft.guild_id AND fc.normalized_term = ft.normalized_term "
            "WHERE ft.guild_id = ? ORDER BY ft.normalized_term",
            (guild.id,),
        ).fetchall()
        terms = [{"term": row["term"], "hits": row["hits"]} for row in term_rows]

        event_rows = db.execute(
            "SELECT user_id, channel_id, match_count, matched_terms, created_at "
            "FROM filter_events WHERE guild_id = ? ORDER BY id DESC LIMIT 25",
            (guild.id,),
        ).fetchall()
        events = []
        for row in event_rows:
            try:
                hit_terms = json.loads(row["matched_terms"])
            except (TypeError, json.JSONDecodeError):
                hit_terms = []
            channel = guild.get_channel(row["channel_id"])
            events.append(
                {
                    "user_id": str(row["user_id"]),
                    "name": user_label(guild, row["user_id"]),
                    "channel": channel.name if channel else str(row["channel_id"]),
                    "matches": row["match_count"],
                    "terms": hit_terms,
                    "created_at": row["created_at"],
                }
            )

        daily_rows = db.execute(
            "SELECT day, message_count, match_count FROM filter_daily_counts "
            "WHERE guild_id = ? ORDER BY day DESC LIMIT 7",
            (guild.id,),
        ).fetchall()
        daily = [
            {"day": row["day"], "messages": row["message_count"], "matches": row["match_count"]}
            for row in reversed(daily_rows)
        ]

        channels = [
            {"id": str(channel.id), "name": channel.name}
            for channel in guild.text_channels
        ]
        return web.json_response(
            {
                "ok": True,
                "guild": {
                    "id": str(guild.id),
                    "name": guild.name,
                    "members": guild.member_count or 0,
                    "icon": guild.icon.url if guild.icon else None,
                },
                "bot": {"ready": bot.is_ready(), "latency_ms": round(bot.latency * 1000) if bot.is_ready() else None},
                "settings": {
                    "filter_enabled": enabled,
                    "welcome_channel_id": str(welcome_id) if welcome_id else "",
                    "log_channel_id": str(log_id) if log_id else "",
                },
                "stats": {
                    "messages": totals["messages"],
                    "matches": totals["matches"],
                    "users": totals["users"],
                    "terms": len(terms),
                },
                "top_users": top_users,
                "terms": terms,
                "events": events,
                "daily": daily,
                "channels": channels,
            }
        )

    async def api_user(request: web.Request) -> web.Response:
        if not require_session(request):
            return _json_error("로그인이 필요해.", 401)
        guild = guild_or_none(request.query.get("guild_id"))
        raw_user_id = request.query.get("user_id", "")
        if guild is None or not raw_user_id.isdigit():
            return _json_error("서버와 올바른 사용자 ID를 입력해 줘.")
        user_id = int(raw_user_id)
        row = db.execute(
            "SELECT message_count, match_count, first_seen, last_seen FROM filter_counts "
            "WHERE guild_id = ? AND user_id = ?",
            (guild.id, user_id),
        ).fetchone()
        term_rows = db.execute(
            "SELECT term, hit_count FROM filter_user_term_counts "
            "WHERE guild_id = ? AND user_id = ? ORDER BY hit_count DESC LIMIT 20",
            (guild.id, user_id),
        ).fetchall()
        return web.json_response(
            {
                "ok": True,
                "user": {
                    "id": str(user_id),
                    "name": user_label(guild, user_id),
                    "messages": row["message_count"] if row else 0,
                    "matches": row["match_count"] if row else 0,
                    "first_seen": row["first_seen"] if row else None,
                    "last_seen": row["last_seen"] if row else None,
                    "terms": [{"term": item["term"], "hits": item["hit_count"]} for item in term_rows],
                },
            }
        )

    async def api_terms(request: web.Request) -> web.Response:
        session = require_session(request)
        if not session:
            return _json_error("로그인이 필요해.", 401)
        if not check_csrf(request, session):
            return _json_error("요청 검증에 실패했어. 페이지를 새로고침해 줘.", 403)
        try:
            payload = await request.json()
        except (json.JSONDecodeError, ValueError):
            return _json_error("잘못된 요청이야.")
        guild = guild_or_none(payload.get("guild_id"))
        action = payload.get("action")
        term = str(payload.get("term", "")).strip()
        if guild is None or action not in {"add", "remove"}:
            return _json_error("서버 또는 작업을 확인해 줘.")
        if not term or len(term) > 80:
            return _json_error("단어나 문구는 1~80자로 입력해 줘.")
        import unicodedata
        normalized = unicodedata.normalize("NFKC", term).casefold().strip()
        if action == "add":
            try:
                db.execute(
                    "INSERT INTO filter_terms (guild_id, term, normalized_term, created_by, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (guild.id, term, normalized, 0, datetime.now(timezone.utc).isoformat()),
                )
                db.commit()
            except Exception as exc:
                if "UNIQUE" in str(exc).upper():
                    return _json_error("이미 등록된 단어나 문구야.")
                log.exception("Dashboard term insert failed")
                return _json_error("단어를 저장하지 못했어.", 500)
            return web.json_response({"ok": True, "message": "금지 단어를 추가했어."})

        cursor = db.execute(
            "DELETE FROM filter_terms WHERE guild_id = ? AND normalized_term = ?",
            (guild.id, normalized),
        )
        db.commit()
        if cursor.rowcount == 0:
            return _json_error("목록에 없는 단어야.", 404)
        return web.json_response({"ok": True, "message": "금지 단어를 삭제했어."})

    async def api_settings(request: web.Request) -> web.Response:
        session = require_session(request)
        if not session:
            return _json_error("로그인이 필요해.", 401)
        if not check_csrf(request, session):
            return _json_error("요청 검증에 실패했어. 페이지를 새로고침해 줘.", 403)
        try:
            payload = await request.json()
        except (json.JSONDecodeError, ValueError):
            return _json_error("잘못된 요청이야.")
        guild = guild_or_none(payload.get("guild_id"))
        if guild is None:
            return _json_error("서버를 찾을 수 없어.", 404)

        def validate_channel(raw: Any):
            if raw in (None, "", "0"):
                return None
            try:
                channel_id = int(raw)
            except (TypeError, ValueError):
                raise ValueError("올바르지 않은 채널이야.")
            valid_ids = {channel.id for channel in guild.text_channels}
            if channel_id not in valid_ids:
                raise ValueError("선택한 채널을 이 서버에서 찾을 수 없어.")
            return channel_id

        try:
            welcome_id = validate_channel(payload.get("welcome_channel_id"))
            log_id = validate_channel(payload.get("log_channel_id"))
        except ValueError as exc:
            return _json_error(str(exc))

        enabled = 1 if payload.get("filter_enabled") is True else 0
        db.execute(
            "INSERT INTO guild_settings (guild_id, filter_enabled, welcome_channel_id, log_channel_id) "
            "VALUES (?, ?, ?, ?) ON CONFLICT(guild_id) DO UPDATE SET "
            "filter_enabled=excluded.filter_enabled, welcome_channel_id=excluded.welcome_channel_id, "
            "log_channel_id=excluded.log_channel_id",
            (guild.id, enabled, welcome_id, log_id),
        )
        db.commit()
        return web.json_response({"ok": True, "message": "서버 설정을 저장했어."})

    app.router.add_get("/", root)
    app.router.add_get("/login", login_page)
    app.router.add_post("/login", login)
    app.router.add_get("/dashboard", dashboard_page)
    app.router.add_post("/logout", logout)
    app.router.add_get("/api/servers", api_servers)
    app.router.add_get("/api/overview", api_overview)
    app.router.add_get("/api/user", api_user)
    app.router.add_post("/api/terms", api_terms)
    app.router.add_post("/api/settings", api_settings)
    app.router.add_static("/static/", DASHBOARD_DIR, show_index=False)
    return app


async def start_dashboard(bot: Any, db: Any):
    app = create_dashboard_app(bot, db)
    runner = web.AppRunner(app, access_log=log)
    await runner.setup()
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    site = web.TCPSite(runner, host, port)
    await site.start()
    log.info("Yeondu dashboard listening on %s:%s", host, port)
    return runner
