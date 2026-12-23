"""WSGI application for the GameIvy realm portal."""

from collections import OrderedDict
from http import HTTPStatus
import json
import logging
import os
import re
from urllib.parse import parse_qs, quote
from pathlib import Path
from threading import Lock
from time import monotonic

from . import portal, site_db
from .accounts import RegistrationError, REALMS, register, validate
from .realm_status import realm_statuses
from .server_stats import maps_online, server_stats

PUBLIC = Path(__file__).resolve().parents[1] / "public"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/assets/hero.webp": ("assets/hero.webp", "image/webp"),
    "/assets/hero-mobile.webp": ("assets/hero-mobile.webp", "image/webp"),
    "/assets/favicon.png": ("assets/favicon.png", "image/png"),
    "/assets/qq-group-548.jpg": ("assets/qq-group-548.jpg", "image/jpeg"),
    "/assets/pay.jpg": ("assets/pay.jpg", "image/jpeg"),
    "/maps": ("maps.html", "text/html; charset=utf-8"),
    "/maps.css": ("maps.css", "text/css; charset=utf-8"),
    "/maps.js": ("maps.js", "text/javascript; charset=utf-8"),
    "/login": ("login.html", "text/html; charset=utf-8"),
    "/account": ("account.html", "text/html; charset=utf-8"),
    "/portal.css": ("portal.css", "text/css; charset=utf-8"),
    "/portal.js": ("portal.js", "text/javascript; charset=utf-8"),
    "/recharge": ("recharge.html", "text/html; charset=utf-8"),
    "/admin": ("admin.html", "text/html; charset=utf-8"),
    "/admin.js": ("admin.js", "text/javascript; charset=utf-8"),
    "/leaderboard": ("leaderboard.html", "text/html; charset=utf-8"),
    "/leaderboard.js": ("leaderboard.js", "text/javascript; charset=utf-8"),
    "/store": ("store.html", "text/html; charset=utf-8"),
    "/store.js": ("store.js", "text/javascript; charset=utf-8"),
    "/bugs": ("bugs.html", "text/html; charset=utf-8"),
    "/bugs.js": ("bugs.js", "text/javascript; charset=utf-8"),
    "/admin/bugs": ("admin-bugs.html", "text/html; charset=utf-8"),
    "/admin-bugs.js": ("admin-bugs.js", "text/javascript; charset=utf-8"),
}
MAPS = PUBLIC / "assets" / "maps"
MAP_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".json": "application/json; charset=utf-8"}
LOG = logging.getLogger(__name__)
ATTEMPTS = OrderedDict()
ATTEMPT_LOCK = Lock()
WINDOW = 600

HEADERS = [
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ("X-Frame-Options", "DENY"),
    ("Content-Security-Policy", "default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'self'"),
]


def allowed_origin(environ):
    origin = environ.get("HTTP_ORIGIN")
    if not origin:
        return environ.get("HTTP_SEC_FETCH_SITE") in (None, "same-origin", "none")
    origins = {x.strip() for x in os.getenv("WOWEB_ORIGINS", "https://wow.gameivy.com").split(",")}
    return origin in origins


def allow_attempt(ip):
    now = monotonic()
    with ATTEMPT_LOCK:
        while ATTEMPTS and next(iter(ATTEMPTS.values()))[0] <= now - WINDOW:
            ATTEMPTS.popitem(last=False)
        if ip not in ATTEMPTS:
            if len(ATTEMPTS) >= 5000:
                return False
            ATTEMPTS[ip] = (now, 1)
            return True
        started, count = ATTEMPTS[ip]
        if count >= 12:
            return False
        ATTEMPTS[ip] = (started, count + 1)
        return True


LOGIN_ATTEMPTS = OrderedDict()
LOGIN_LOCK = Lock()
LOGIN_WINDOW = 600
LOGIN_LIMIT = 8
SESSION_COOKIE = "woweb_session"


def allow_login(ip):
    now = monotonic()
    with LOGIN_LOCK:
        while LOGIN_ATTEMPTS and next(iter(LOGIN_ATTEMPTS.values()))[0] <= now - LOGIN_WINDOW:
            LOGIN_ATTEMPTS.popitem(last=False)
        if len(LOGIN_ATTEMPTS) >= 5000:
            return False
        started, count = LOGIN_ATTEMPTS.get(ip, (now, 0))
        if count >= LOGIN_LIMIT:
            return False
        LOGIN_ATTEMPTS[ip] = (started, count + 1)
        return True


def read_json(environ, limit=4096):
    if environ.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
        return None
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
    except ValueError:
        return None
    if not 0 < length <= limit:
        return None
    try:
        return json.loads(environ["wsgi.input"].read(length))
    except (UnicodeError, ValueError):
        return None


def cookie(environ, name):
    for part in (environ.get("HTTP_COOKIE") or "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == name:
            return value
    return ""


def is_secure(environ):
    proto = environ.get("HTTP_X_FORWARDED_PROTO") or environ.get("wsgi.url_scheme") or "http"
    return proto.split(",")[0].strip() == "https"


def user_cookie(username, environ, clear=False):
    """Readable cookie so the nav can render the right label before paint."""
    value = "" if clear else quote(str(username or ""), safe="")
    parts = [f"woweb_user={value}", "Path=/", "SameSite=Lax",
             f"Max-Age={0 if clear else portal.SESSION_TTL}"]
    if is_secure(environ):
        parts.append("Secure")
    return ("Set-Cookie", "; ".join(parts))


def admin_cookie(is_admin, environ):
    parts = [f"woweb_admin={'1' if is_admin else ''}", "Path=/", "SameSite=Lax",
             f"Max-Age={portal.SESSION_TTL if is_admin else 0}"]
    if is_secure(environ):
        parts.append("Secure")
    return ("Set-Cookie", "; ".join(parts))


def session_cookie(token, environ, clear=False):
    parts = [
        f"{SESSION_COOKIE}={token if not clear else ''}",
        "Path=/",
        "HttpOnly",
        "SameSite=Lax",
        f"Max-Age={0 if clear else portal.SESSION_TTL}",
    ]
    if is_secure(environ):
        parts.append("Secure")
    return ("Set-Cookie", "; ".join(parts))


def client_ip(environ):
    forwarded = environ.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return environ.get("REMOTE_ADDR") or "unknown"


def login(environ, start):
    if not allowed_origin(environ):
        return api(start, 403, {"message": "请从官网登录页面提交。"})
    ip = client_ip(environ)
    if not allow_login(ip):
        return api(start, 429, {"message": "登录尝试过于频繁，请 10 分钟后再试。"}, [("Retry-After", str(LOGIN_WINDOW))])
    payload = read_json(environ)
    if not isinstance(payload, dict):
        return api(start, 400, {"message": "提交内容格式有误。"})
    realm = payload.get("realm") or "mop"
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    if realm not in REALMS or not username or not password:
        return api(start, 400, {"message": "请填写账号和密码。"})
    # 登录只校验字符集：老账号可能是 1-4 位，长度限制只用于注册
    if not (1 <= len(username) <= 32) or not re.fullmatch(r"[A-Za-z0-9]+", username):
        return api(start, 400, {"message": "账号格式不正确。"})
    try:
        row = portal.verify_password(realm, username, password)
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    except Exception as error:  # noqa: BLE001 - surface as service error, never crash
        LOG.error("Login check failed (%s)", type(error).__name__)
        return api(start, 503, {"message": "登录服务暂不可用，请稍后再试。"})
    if not row:
        site_db.audit("login_failed", actor=username.upper(), ip=ip, detail=realm)
        return api(start, 401, {"message": "账号或密码不正确。"})
    token = portal.create_session(row["id"], row["username"], realm, ip)
    portal.record_login(row["id"], row["username"], realm, ip,
                        environ.get("HTTP_USER_AGENT"), True)
    site_db.audit("login", actor=row["username"], ip=ip, detail=realm)
    try:
        is_admin = portal.gm_level(row["id"]) >= portal.ADMIN_GM_LEVEL
    except Exception:  # noqa: BLE001 - never block login on the gm lookup
        is_admin = False
    return api(start, 200, {"ok": True, "username": row["username"], "realm": realm, "admin": is_admin},
               extra=[session_cookie(token, environ), user_cookie(row["username"], environ),
                      admin_cookie(is_admin, environ)])


def me(environ, start):
    session = portal.load_session(cookie(environ, SESSION_COOKIE))
    if not session:
        return api(start, 401, {"message": "请先登录。"})
    try:
        data = portal.snapshot(session)
        data["gm_level"] = portal.gm_level(session["account_id"])
        chars = data.get("characters") or []
        data["default_character"] = chars[0]["name"] if chars else ""
        data["can_comment"] = portal.can_comment(session, data["gm_level"])
        data["logins"] = portal.login_history(session["account_id"])
        data["game_last_login"] = portal.game_last_login(session["account_id"])
    except Exception as error:  # noqa: BLE001
        LOG.error("Account snapshot failed (%s)", type(error).__name__)
        return api(start, 503, {"message": "账号数据暂时读取失败，请稍后再试。"})
    return api(start, 200, data)


def current_session(environ):
    return portal.load_session(cookie(environ, SESSION_COOKIE))


def recharge(environ, start):
    session = current_session(environ)
    if not session:
        return api(start, 401, {"message": "请先登录。"})
    if not allowed_origin(environ):
        return api(start, 403, {"message": "请从官网页面提交。"})
    payload = read_json(environ)
    if not isinstance(payload, dict):
        return api(start, 400, {"message": "提交内容格式有误。"})
    try:
        order = portal.create_order(
            session, payload.get("amount"), payload.get("tail6"),
            payload.get("trade_time"), payload.get("note", ""), payload.get("items"),
        )
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    except Exception as error:  # noqa: BLE001
        LOG.error("Order creation failed (%s)", type(error).__name__)
        return api(start, 503, {"message": "订单登记失败，请稍后再试。"})
    return api(start, 201, order)


def require_admin(environ):
    session = current_session(environ)
    if not session:
        raise portal.LoginError("请先登录。", 401)
    if portal.gm_level(session["account_id"]) < portal.ADMIN_GM_LEVEL:
        raise portal.LoginError("没有管理权限。", 403)
    return session


def admin_orders_api(environ, start):
    try:
        require_admin(environ)
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    status = None
    query = environ.get("QUERY_STRING", "")
    for part in query.split("&"):
        key, _, value = part.partition("=")
        if key == "status" and value in ("pending", "approving", "approved", "rejected", "reverted"):
            status = value
    return api(start, 200, {"orders": portal.admin_orders(status)})


def admin_orders_stats_api(environ, start):
    try:
        require_admin(environ)
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    return api(start, 200, {"stats": portal.admin_order_stats()})


def admin_action(environ, start, action):
    try:
        session = require_admin(environ)
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    if not allowed_origin(environ):
        return api(start, 403, {"message": "请从官网页面提交。"})
    payload = read_json(environ)
    if not isinstance(payload, dict) or not str(payload.get("id", "")).isdigit():
        return api(start, 400, {"message": "订单参数有误。"})
    order_id = int(payload["id"])
    note = payload.get("note", "")
    ip = client_ip(environ)
    try:
        if action == "approve":
            result = portal.approve_order(order_id, session["username"], ip)
        elif action == "reject":
            result = portal.reject_order(order_id, session["username"], ip, note)
        elif action == "revert":
            result = portal.revert_order(order_id, session["username"], ip, note)
        else:
            result = portal.reconcile_order(order_id, session["username"], ip)
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    except Exception as error:  # noqa: BLE001
        LOG.error("Admin action %s failed (%s)", action, type(error).__name__)
        return api(start, 503, {"message": "操作失败，请稍后再试或手工核对。"})
    return api(start, 200, result)


def change_password(environ, start):
    session = current_session(environ)
    if not session:
        return api(start, 401, {"message": "请先登录。"})
    if not allowed_origin(environ):
        return api(start, 403, {"message": "请从官网页面提交。"})
    payload = read_json(environ)
    if not isinstance(payload, dict):
        return api(start, 400, {"message": "提交内容格式有误。"})
    try:
        result = portal.change_password(
            session, payload.get("old_password", ""), payload.get("new_password", ""),
            keep_token=cookie(environ, SESSION_COOKIE),
        )
    except portal.LoginError as error:
        site_db.audit("password_change_failed", actor=session["username"], ip=client_ip(environ))
        return api(start, error.status, {"message": str(error)})
    except Exception as error:  # noqa: BLE001
        LOG.error("Password change failed (%s)", type(error).__name__)
        return api(start, 503, {"message": "修改密码失败，请稍后再试。"})
    return api(start, 200, result)


def logout_others(environ, start):
    session = current_session(environ)
    if not session:
        return api(start, 401, {"message": "请先登录。"})
    if not allowed_origin(environ):
        return api(start, 403, {"message": "请从官网页面提交。"})
    portal.logout_others(session)
    return api(start, 200, {"ok": True},
               extra=[session_cookie("", environ, clear=True), user_cookie("", environ, clear=True),
                      admin_cookie(False, environ)])


def submit_bug(environ, start):
    session = current_session(environ)
    if not session:
        return api(start, 401, {"message": "请先登录。"})
    if not allowed_origin(environ):
        return api(start, 403, {"message": "请从官网页面提交。"})
    payload = read_json(environ, limit=3 * 1024 * 1024)
    if not isinstance(payload, dict):
        return api(start, 400, {"message": "提交内容格式有误（截图过大？请压缩后重试）。"})
    try:
        bug = portal.create_bug(
            session, payload.get("category"), payload.get("title"), payload.get("detail"),
            payload.get("character", ""), payload.get("contact", ""),
            payload.get("image"), portal.gm_level(session["account_id"]),
        )
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    except Exception as error:  # noqa: BLE001
        LOG.error("Bug report failed (%s)", type(error).__name__)
        return api(start, 503, {"message": "提交失败，请稍后再试。"})
    return api(start, 201, bug)


def bug_image(environ, start):
    """Serve a bug screenshot to its owner or to a GM."""
    session = current_session(environ)
    if not session:
        return api(start, 401, {"message": "请先登录。"})
    bug_id = ""
    for part in environ.get("QUERY_STRING", "").split("&"):
        key, _, value = part.partition("=")
        if key == "id":
            bug_id = value
    if not bug_id.isdigit():
        return api(start, 400, {"message": "参数有误。"})
    with site_db.connection() as db:
        row = db.execute("SELECT account_id, image FROM woweb_bug WHERE id = ?", (int(bug_id),)).fetchone()
    if not row or not row["image"]:
        return api(start, 404, {"message": "截图不存在。"})
    if row["account_id"] != session["account_id"] and portal.gm_level(session["account_id"]) < portal.ADMIN_GM_LEVEL:
        return api(start, 403, {"message": "没有权限。"})
    path = portal.BUG_IMAGE_DIR / row["image"]
    if not path.is_file():
        return api(start, 404, {"message": "截图文件缺失。"})
    suffix = path.suffix.lower()
    mime = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(suffix, "application/octet-stream")
    return respond(start, 200, mime, path.read_bytes(), cache="private, max-age=600")


def my_bugs_api(environ, start):
    session = current_session(environ)
    if not session:
        return api(start, 401, {"message": "请先登录。"})
    return api(start, 200, {"bugs": portal.my_bugs(session["account_id"])})


def public_bugs_api(environ, start):
    """公开议题列表：无需登录，所有人可见（不含截图与联系方式）。"""
    query = parse_qs(environ.get("QUERY_STRING", ""))
    status = (query.get("status") or [""])[0]
    bug_id = None
    if "id" in query:
        try:
            bug_id = int(query["id"][0])
        except (TypeError, ValueError):
            bug_id = 0
        if bug_id <= 0:
            return api(start, 400, {"message": "反馈编号不合法。"})
    try:
        bugs = portal.public_bugs(status or None, bug_id=bug_id)
    except Exception as error:  # noqa: BLE001
        LOG.error("Public bug list failed (%s)", type(error).__name__)
        return api(start, 503, {"message": "列表读取失败，请稍后再试。"})
    session = current_session(environ)
    gm = portal.gm_level(session["account_id"]) if session else 0
    for bug in bugs:
        bug["mine"] = bool(session) and bug.get("account_id") == session["account_id"]
        bug["can_see_image"] = bug["mine"] or gm >= portal.ADMIN_GM_LEVEL
        bug.pop("account_id", None)
    return api(start, 200, {"bugs": bugs})


def bug_comment_api(environ, start):
    session = current_session(environ)
    if not session:
        return api(start, 401, {"message": "请先登录后再留言。"})
    if not allowed_origin(environ):
        return api(start, 403, {"message": "请从官网页面提交。"})
    payload = read_json(environ, limit=3 * 1024 * 1024)
    if not isinstance(payload, dict):
        return api(start, 400, {"message": "留言格式有误（截图过大？请压缩后重试）。"})
    try:
        gm = portal.gm_level(session["account_id"])
        comment = portal.add_bug_comment(
            session, payload.get("bug_id"), payload.get("body"),
            payload.get("character", ""), gm, payload.get("image"),
        )
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    except Exception as error:  # noqa: BLE001
        LOG.error("Bug comment failed (%s)", type(error).__name__)
        return api(start, 503, {"message": "留言失败，请稍后再试。"})
    return api(start, 201, comment)


def comment_image(environ, start):
    """Serve a screenshot attached to a public comment."""
    comment_id = ""
    for part in environ.get("QUERY_STRING", "").split("&"):
        key, _, value = part.partition("=")
        if key == "id":
            comment_id = value
    if not comment_id.isdigit():
        return api(start, 400, {"message": "参数有误。"})
    with site_db.connection() as db:
        row = db.execute("SELECT image FROM woweb_bug_comment WHERE id = ?", (int(comment_id),)).fetchone()
    if not row or not row["image"]:
        return api(start, 404, {"message": "截图不存在。"})
    path = portal.BUG_IMAGE_DIR / row["image"]
    if not path.is_file():
        return api(start, 404, {"message": "截图文件缺失。"})
    suffix = path.suffix.lower()
    mime = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(suffix, "application/octet-stream")
    return respond(start, 200, mime, path.read_bytes(), cache="public, max-age=3600")


def admin_bugs_api(environ, start):
    try:
        require_admin(environ)
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    status = None
    for part in environ.get("QUERY_STRING", "").split("&"):
        key, _, value = part.partition("=")
        if key == "status" and value in portal.BUG_STATUS:
            status = value
    return api(start, 200, {"bugs": portal.admin_bugs(status)})


def admin_bug_update(environ, start):
    try:
        session = require_admin(environ)
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    if not allowed_origin(environ):
        return api(start, 403, {"message": "请从官网页面提交。"})
    payload = read_json(environ)
    if not isinstance(payload, dict) or not str(payload.get("id", "")).isdigit():
        return api(start, 400, {"message": "参数有误。"})
    try:
        result = portal.update_bug(
            int(payload["id"]), payload.get("status"), payload.get("note"),
            session["username"], client_ip(environ),
        )
    except portal.LoginError as error:
        return api(start, error.status, {"message": str(error)})
    except Exception as error:  # noqa: BLE001
        LOG.error("Bug update failed (%s)", type(error).__name__)
        return api(start, 503, {"message": "更新失败，请稍后再试。"})
    return api(start, 200, result)


def logout(environ, start):
    token = cookie(environ, SESSION_COOKIE)
    session = portal.load_session(token)
    portal.destroy_session(token)
    if session:
        site_db.audit("logout", actor=session["username"], ip=client_ip(environ))
    return api(start, 200, {"ok": True},
               extra=[session_cookie("", environ, clear=True), user_cookie("", environ, clear=True),
                      admin_cookie(False, environ)])


def respond(start, code, content, data, cache="no-store", extra=(), head=False):
    start(f"{code} {HTTPStatus(code).phrase}",
          HEADERS + [("Content-Type", content), ("Content-Length", str(len(data))), ("Cache-Control", cache)] + list(extra))
    return [b"" if head else data]


def api(start, code, payload, extra=()):
    data = json.dumps(payload, ensure_ascii=False, default=str).encode()
    return respond(start, code, "application/json; charset=utf-8", data, extra=extra)


def create_registration(environ, start):
    if not allowed_origin(environ):
        return api(start, 403, {"message": "请从官网注册页面提交。"})
    if environ.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
        return api(start, 415, {"message": "不支持此提交格式。"})
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
    except ValueError:
        length = 0
    if not 0 < length <= 4096:
        return api(start, 400, {"message": "提交内容为空或过长。"})
    if not allow_attempt(environ.get("REMOTE_ADDR") or "unknown"):
        return api(start, 429, {"message": "操作过于频繁，请稍后再试。"}, [("Retry-After", str(WINDOW))])
    try:
        payload = json.loads(environ["wsgi.input"].read(length))
    except (UnicodeError, ValueError):
        return api(start, 400, {"message": "提交内容格式有误。"})
    try:
        realm, username, password, email = validate(payload)
        register(realm, username, password, email)
    except RegistrationError as error:
        details = {"message": str(error)}
        if error.field:
            details["field"] = error.field
        return api(start, error.status, details)
    except Exception as error:
        LOG.error("Account provisioning failed (%s)", type(error).__name__)
        return api(start, 503, {"message": "注册服务暂不可用，请稍后再试。"})
    return api(start, 201, {"realm": realm.code, "username": username})


def application(environ, start):
    method, path = environ["REQUEST_METHOD"], environ.get("PATH_INFO", "/")
    # 可分享的公开议题地址：/bugs/<编号> 是单条议题，/bugs/status/<状态> 是分类列表。
    # 两种语义使用不同的路径层级；都是 GET 请求，返回同一个浏览器端应用。
    bug_status = re.fullmatch(r"/bugs/status/([^/]+)/?", path)
    if (method in ("GET", "HEAD")
            and (path in ("/bugs", "/bugs/")
                 or re.fullmatch(r"/bugs/[1-9][0-9]*/?", path)
                 or (bug_status and bug_status.group(1) in portal.BUG_STATUS))):
        return respond(start, 200, "text/html; charset=utf-8", (PUBLIC / "bugs.html").read_bytes(),
                       cache="no-store", head=method == "HEAD")
    if path == "/api/register":
        if method != "POST":
            return api(start, 405, {"message": "请使用注册表单提交。"}, [("Allow", "POST")])
        return create_registration(environ, start)
    if path == "/api/login":
        if method != "POST":
            return api(start, 405, {"message": "请使用登录表单提交。"}, [("Allow", "POST")])
        return login(environ, start)
    if path == "/api/logout":
        if method != "POST":
            return api(start, 405, {"message": "请使用退出按钮。"}, [("Allow", "POST")])
        return logout(environ, start)
    if path == "/api/me" and method == "GET":
        return me(environ, start)
    if path == "/api/password":
        if method != "POST":
            return api(start, 405, {"message": "请使用密码表单提交。"}, [("Allow", "POST")])
        return change_password(environ, start)
    if path == "/api/logout-others":
        if method != "POST":
            return api(start, 405, {"message": "请使用按钮提交。"}, [("Allow", "POST")])
        return logout_others(environ, start)
    if path == "/api/bugs":
        if method == "POST":
            return submit_bug(environ, start)
        if method == "GET":
            return my_bugs_api(environ, start)
        return api(start, 405, {"message": "不支持的方法。"}, [("Allow", "GET, POST")])
    if path == "/api/bugs/public" and method == "GET":
        return public_bugs_api(environ, start)
    if path == "/api/bugs/comment":
        if method != "POST":
            return api(start, 405, {"message": "请使用留言表单提交。"}, [("Allow", "POST")])
        return bug_comment_api(environ, start)
    if path == "/api/bugs/image" and method == "GET":
        return bug_image(environ, start)
    if path == "/api/bugs/comment-image" and method == "GET":
        return comment_image(environ, start)
    if path == "/api/admin/bugs" and method == "GET":
        return admin_bugs_api(environ, start)
    if path == "/api/admin/bugs/update" and method == "POST":
        return admin_bug_update(environ, start)
    if path == "/api/recharge":
        if method != "POST":
            return api(start, 405, {"message": "请使用充值表单提交。"}, [("Allow", "POST")])
        return recharge(environ, start)
    if path == "/api/admin/orders/stats" and method == "GET":
        return admin_orders_stats_api(environ, start)
    if path == "/api/admin/orders" and method == "GET":
        return admin_orders_api(environ, start)
    if path.startswith("/api/admin/orders/") and method == "POST":
        action = path.rsplit("/", 1)[-1]
        if action in ("approve", "reject", "revert", "reconcile"):
            return admin_action(environ, start, action)
        return api(start, 404, {"message": "未知操作。"})
    if path == "/api/leaderboard" and method == "GET":
        try:
            return api(start, 200, portal.leaderboards())
        except Exception as error:  # noqa: BLE001
            LOG.error("Leaderboard failed (%s)", type(error).__name__)
            return api(start, 503, {"message": "排行榜暂时不可用。"})
    if path == "/api/store" and method == "GET":
        try:
            return api(start, 200, portal.store_catalog())
        except Exception as error:  # noqa: BLE001
            LOG.error("Store catalog failed (%s)", type(error).__name__)
            return api(start, 503, {"message": "商城目录暂时不可用。"})
    if path == "/api/realms" and method == "GET":
        return api(start, 200, realm_statuses())
    if path == "/api/stats" and method == "GET":
        return api(start, 200, server_stats())
    if path == "/api/maps/online" and method == "GET":
        return api(start, 200, maps_online())
    if path.startswith("/assets/maps/") and method in ("GET", "HEAD"):
        rel = path[len("/assets/maps/"):]
        if rel and ".." not in rel.split("/") and not rel.startswith("/"):
            file = (MAPS / rel).resolve()
            if MAPS.resolve() in file.parents and file.is_file():
                mime = MAP_TYPES.get(file.suffix.lower(), "application/octet-stream")
                return respond(start, 200, mime, file.read_bytes(),
                               cache="public, max-age=3600", head=method == "HEAD")
    if path in STATIC and method in ("GET", "HEAD"):
        name, mime = STATIC[path]
        file = PUBLIC / name
        if file.is_file():
            cache = "public, max-age=3600" if name.startswith("assets/") else "no-store"
            return respond(start, 200, mime, file.read_bytes(), cache=cache, head=method == "HEAD")
    return api(start, 404, {"message": "页面不存在。"})


site_db.initialise()
