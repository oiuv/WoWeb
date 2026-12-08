"""WSGI application for the GameIvy realm portal."""

from collections import OrderedDict
from http import HTTPStatus
import json
import logging
import os
from pathlib import Path
from threading import Lock
from time import monotonic

from .accounts import RegistrationError, register, validate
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
    "/maps": ("maps.html", "text/html; charset=utf-8"),
    "/maps.css": ("maps.css", "text/css; charset=utf-8"),
    "/maps.js": ("maps.js", "text/javascript; charset=utf-8"),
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


def respond(start, code, content, data, cache="no-store", extra=(), head=False):
    start(f"{code} {HTTPStatus(code).phrase}",
          HEADERS + [("Content-Type", content), ("Content-Length", str(len(data))), ("Cache-Control", cache)] + list(extra))
    return [b"" if head else data]


def api(start, code, payload, extra=()):
    data = json.dumps(payload, ensure_ascii=False).encode()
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
    if path == "/api/register":
        if method != "POST":
            return api(start, 405, {"message": "请使用注册表单提交。"}, [("Allow", "POST")])
        return create_registration(environ, start)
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
            cache = "public, max-age=3600" if name.startswith("assets/") else "no-cache"
            return respond(start, 200, mime, file.read_bytes(), cache=cache, head=method == "HEAD")
    return api(start, 404, {"message": "页面不存在。"})
