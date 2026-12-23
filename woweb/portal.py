"""Player portal logic: login verification, sessions, account snapshot.

Game data is read through the existing low-privilege accounts
(``WOWEB_MOP_DB_*`` for the account row, ``WOWEB_STATS_DB_*`` for characters).
Nothing here changes the game schema; the only write is the points increment
performed when a GM approves a recharge (``credit_points``).
"""

from __future__ import annotations

from datetime import datetime
from hashlib import sha1, sha256
import logging
import os
import re
import secrets
import sqlite3
import time

from .accounts import REALMS, configuration as auth_configuration, password_digest
from . import site_db

LOG = logging.getLogger(__name__)

SRP_MODULUS = int("894B645E89E1535BBDAD5B8B290650530801B18EBFBF5E8FAB3C82872A3E9BB7", 16)
SRP_GENERATOR = 7
SESSION_TTL = 7 * 24 * 3600
POINTS_SCALE = 10000
MAX_POINTS = 200000  # safety cap: 20 万点 (2e9 dp 以内)


class LoginError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def stats_configuration():
    host = os.getenv("WOWEB_STATS_DB_HOST")
    user = os.getenv("WOWEB_STATS_DB_USER")
    password = os.getenv("WOWEB_STATS_DB_PASSWORD")
    if not (host and user and password):
        return None
    try:
        port = int(os.getenv("WOWEB_STATS_DB_PORT") or 3306)
    except ValueError:
        return None
    return {
        "host": host, "port": port, "user": user, "password": password,
        "charset": "utf8mb4", "connect_timeout": 4, "read_timeout": 6,
        "write_timeout": 6, "autocommit": True, "binary_prefix": True,
    }


def verify_password(realm_code, username, password):
    """Return the account row when the password matches, otherwise None."""
    realm = REALMS.get(realm_code)
    if realm is None:
        return None
    options = auth_configuration(realm)
    if options is None:
        raise LoginError("该版本暂未开放登录。", 503)

    import pymysql

    columns = "id, username, dp, gmlevel"
    extra = ", s, v, sha_pass_hash" if realm_code == "mop" else ", salt, verifier"
    with pymysql.connect(**options) as connection:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(
                f"SELECT {columns}{extra} FROM account WHERE username = %s",
                (username.upper(),),
            )
            row = cursor.fetchone()
    if not row:
        return None

    digest = password_digest(username.upper(), password.upper())
    if realm_code == "mop":
        stored_salt, stored_verifier = (row.get("s") or "").strip(), (row.get("v") or "").strip()
        if stored_salt and stored_verifier:
            salt = bytes.fromhex(stored_salt)[::-1]
            exponent = int.from_bytes(sha1(salt + digest).digest(), "little")
            computed = pow(SRP_GENERATOR, exponent, SRP_MODULUS).to_bytes(32, "big").hex().upper()
            if computed != stored_verifier.upper():
                return None
        elif (row.get("sha_pass_hash") or "").upper() != digest.hex().upper():
            return None
    else:
        salt, verifier = row.get("salt") or b"", row.get("verifier") or b""
        if isinstance(salt, str):
            salt = bytes.fromhex(salt)
        if isinstance(verifier, str):
            verifier = bytes.fromhex(verifier)
        if not salt or not verifier:
            return None
        exponent = int.from_bytes(sha1(salt + digest).digest(), "little")
        computed = pow(SRP_GENERATOR, exponent, SRP_MODULUS).to_bytes(32, "little")
        if computed != verifier:
            return None
    return row


def create_session(account_id, username, realm_code, ip):
    token = secrets.token_hex(32)
    now = int(time.time())
    with site_db.connection() as db:
        db.execute(
            "INSERT INTO woweb_session (token_hash, account_id, username, realm, ip, created_at, last_seen, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (sha256(token.encode()).hexdigest(), account_id, username, realm_code, ip, now, now, now + SESSION_TTL),
        )
        db.execute("DELETE FROM woweb_session WHERE expires_at < ?", (now,))
    return token


def load_session(token):
    if not token:
        return None
    token_hash = sha256(token.encode()).hexdigest()
    now = int(time.time())
    with site_db.connection() as db:
        row = db.execute(
            "SELECT account_id, username, realm, expires_at FROM woweb_session WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        if not row or row["expires_at"] < now:
            return None
        db.execute("UPDATE woweb_session SET last_seen = ? WHERE token_hash = ?", (now, token_hash))
    return dict(row)


def destroy_session(token):
    if not token:
        return
    with site_db.connection() as db:
        db.execute("DELETE FROM woweb_session WHERE token_hash = ?", (sha256(token.encode()).hexdigest(),))


def characters(account_id):
    options = stats_configuration()
    if options is None:
        return []
    import pymysql

    sql = """
        SELECT c.guid, c.name, c.level, c.race, c.class, c.gender, c.online,
               c.map, c.zone, c.logout_time, g.name AS guild
        FROM characters.characters c
        LEFT JOIN characters.guild_member gm ON gm.guid = c.guid
        LEFT JOIN characters.guild g ON g.guildid = gm.guildid
        WHERE c.account = %s
        ORDER BY c.level DESC, c.name
    """
    with pymysql.connect(**options) as connection:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(sql, (account_id,))
            return list(cursor.fetchall())


def token_grants(account_id, limit=20):
    """Battle.net point grants from in-game tokens (auth.wow_token)."""
    options = stats_configuration()
    if options is None:
        return []
    import pymysql

    sql = """
        SELECT w.id, w.characterGuid, w.coins, DATE_FORMAT(w.date, '%%Y-%%m-%%d %%H:%%i:%%s') AS date, c.name AS character_name
        FROM auth.wow_token w
        LEFT JOIN characters.characters c ON c.guid = w.characterGuid
        WHERE w.accountId = %s
        ORDER BY w.id DESC
        LIMIT %s
    """
    try:
        with pymysql.connect(**options) as connection:
            with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute(sql, (account_id, limit))
                return list(cursor.fetchall())
    except pymysql.err.OperationalError:
        LOG.warning("wow_token is not readable with the current site account")
        return []


def purchases(account_id, limit=20):
    """Store purchases (auth.battlepay_log) with product names resolved."""
    options = stats_configuration()
    if options is None:
        return []
    import pymysql

    sql = """
        SELECT b.id, b.item, b.price, DATE_FORMAT(b.date, '%%Y-%%m-%%d %%H:%%i:%%s') AS date, b.characterGuid, c.name AS character_name
        FROM auth.battlepay_log b
        LEFT JOIN characters.characters c ON c.guid = b.characterGuid
        WHERE b.accountId = %s
        ORDER BY b.id DESC
        LIMIT %s
    """
    try:
        with pymysql.connect(**options) as connection:
            with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute(sql, (account_id, limit))
                rows = list(cursor.fetchall())
    except pymysql.err.OperationalError:
        LOG.warning("battlepay_log is not readable with the current site account")
        return []

    names = {}
    entries = {row["item"] for row in rows if row["item"]}
    if entries:
        try:
            with pymysql.connect(**options) as connection:
                with connection.cursor() as cursor:
                    placeholders = ",".join(["%s"] * len(entries))
                    cursor.execute(
                        "SELECT itemId, productId FROM world.battle_pay_product_items "
                        f"WHERE itemId IN ({placeholders})",
                        tuple(entries),
                    )
                    products = dict(cursor.fetchall())
                    if products:
                        product_ids = tuple(set(products.values()))
                        cursor.execute(
                            "SELECT id, title FROM world.battle_pay_product "
                            f"WHERE id IN ({','.join(['%s'] * len(product_ids))})",
                            product_ids,
                        )
                        titles = dict(cursor.fetchall())
                        names = {item: titles.get(pid) for item, pid in products.items()}
        except pymysql.err.OperationalError:
            LOG.warning("store product names are not readable with the current site account")
    for row in rows:
        row["product"] = names.get(row["item"])
    return rows


def orders(account_id, limit=20):
    with site_db.connection() as db:
        rows = db.execute(
            "SELECT id, order_no, amount_yuan, points, status, tail6, trade_time, created_at, dp_after, items "
            "FROM woweb_order WHERE account_id = ? ORDER BY id DESC LIMIT ?",
            (account_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def snapshot(session):
    """Everything the account page shows for a logged-in player."""
    options = auth_configuration(REALMS[session["realm"]])
    dp = 0
    if options is not None:
        import pymysql

        with pymysql.connect(**options) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT dp FROM account WHERE id = %s", (session["account_id"],))
                row = cursor.fetchone()
                dp = int(row[0]) if row else 0
    return {
        "username": session["username"],
        "realm": session["realm"],
        "points": round(dp / POINTS_SCALE, 2),
        "characters": characters(session["account_id"]),
        "orders": orders(session["account_id"]),
        "grants": token_grants(session["account_id"]),
        "purchases": purchases(session["account_id"]),
    }


def credit_points(account_id, points, operator, ip):
    """Add points to an account. Returns (before, after) in raw dp units."""
    if not isinstance(points, int) or points <= 0 or points > MAX_POINTS:
        raise LoginError("点数不合法。", 400)
    delta = points * POINTS_SCALE
    options = auth_configuration(REALMS["mop"])
    if options is None:
        raise LoginError("点数服务暂不可用。", 503)
    import pymysql

    with pymysql.connect(**options) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT dp FROM account WHERE id = %s FOR UPDATE", (account_id,))
            row = cursor.fetchone()
            if not row:
                raise LoginError("账号不存在。", 404)
            before = int(row[0])
            cursor.execute("UPDATE account SET dp = dp + %s WHERE id = %s", (delta, account_id))
        connection.commit()
    after = before + delta
    site_db.audit("credit_points", actor=operator, ip=ip, target=str(account_id),
                  detail=f"+{points} 点 ({delta} dp), {before} -> {after}")
    return before, after

# ---------------------------------------------------------------- 二期：充值

MAX_YUAN = 5000
# 常春藤游戏收款码上可选的商品面额（元），与前端保持一致
PRODUCT_PRICES = (20, 50, 100, 220, 258)
DAILY_ORDERS = 3
ADMIN_GM_LEVEL = 3


def gm_level(account_id):
    """Highest realm gmlevel for the account; 0 when it has no admin row."""
    options = stats_configuration()
    if options is not None:
        import pymysql

        try:
            with pymysql.connect(**options) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT MAX(gmlevel) FROM auth.account_access WHERE id = %s",
                        (account_id,),
                    )
                    row = cursor.fetchone()
                    if row and row[0] is not None:
                        return int(row[0])
        except Exception:  # noqa: BLE001 - fall back to the account column
            LOG.warning("account_access is not readable", exc_info=True)
    options = auth_configuration(REALMS["mop"])
    if options is None:
        return 0
    import pymysql

    try:
        with pymysql.connect(**options) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT gmlevel FROM account WHERE id = %s", (account_id,))
                row = cursor.fetchone()
                return int(row[0]) if row else 0
    except Exception:  # noqa: BLE001
        return 0


def points_raw(account_id):
    options = auth_configuration(REALMS["mop"])
    if options is None:
        raise LoginError("点数服务暂不可用。", 503)
    import pymysql

    with pymysql.connect(**options) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT dp FROM account WHERE id = %s", (account_id,))
            row = cursor.fetchone()
            return int(row[0]) if row else 0


def create_order(session, amount_yuan, tail6, trade_time, note="", items=None):
    """Register a recharge order; the GM approves it later.

    The player only states how much money they paid; ``items`` is optional
    bookkeeping (product combination) and never changes the amount.
    """
    try:
        amount = int(amount_yuan)
    except (TypeError, ValueError):
        raise LoginError("请填写充值金额（整数元）。", 400)
    if not 1 <= amount <= MAX_YUAN:
        raise LoginError(f"充值金额须在 1–{MAX_YUAN} 元之间。", 400)
    picked = {}
    if isinstance(items, dict):
        for raw_price, raw_count in items.items():
            try:
                price, count = int(raw_price), int(raw_count)
            except (TypeError, ValueError):
                continue
            if price in PRODUCT_PRICES and 0 < count <= 99:
                picked[str(price)] = count
    tail6 = str(tail6 or "").strip()
    if not (len(tail6) == 6 and tail6.isdigit()):
        raise LoginError("支付订单尾号须为 6 位数字。", 400)
    trade_time = str(trade_time or "").strip().replace("T", " ")
    if len(trade_time) == 16:
        trade_time += ":00"
    if not trade_time:
        raise LoginError("请填写交易时间。", 400)
    try:
        datetime.strptime(trade_time, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise LoginError("交易时间格式不正确。", 400)

    note = str(note or "").strip()
    if note and not (note.isdigit() and 5 <= len(note) <= 12):
        raise LoginError("联系 QQ 须为 5–12 位数字，不填可以留空。", 400)

    points = amount  # 1 元 = 1 商城点数
    dp_delta = points * POINTS_SCALE
    with site_db.connection() as db:
        today = db.execute(
            "SELECT COUNT(*) FROM woweb_order WHERE account_id = ? AND created_at >= date('now','localtime')",
            (session["account_id"],),
        ).fetchone()[0]
        if today >= DAILY_ORDERS:
            raise LoginError("今天登记的订单已达上限，请明天再试或联系管理员。", 429)
        order_no = ("R" + datetime.now().strftime("%Y%m%d%H%M%S") + f"{session['account_id']:03d}"
                    + secrets.token_hex(2).upper())
        detail = " + ".join(f"{price}×{count}" for price, count in picked.items()) if picked else ""
        try:
            cursor = db.execute(
                "INSERT INTO woweb_order (order_no, account_id, username, realm, amount_yuan, points, dp_delta, "
                "tail6, trade_time, note, items) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (order_no, session["account_id"], session["username"], session["realm"],
                 amount, points, dp_delta, tail6, trade_time, str(note or "")[:200], detail),
            )
        except sqlite3.IntegrityError as error:
            if "order_no" in str(error):
                raise LoginError("订单号生成冲突，请重试一次。", 409)
            raise LoginError("这笔收款已经被登记过了，请核对尾号和交易时间。", 409)
        order_id = cursor.lastrowid
    site_db.audit("order_create", actor=session["username"], target=str(order_id),
                  detail=f"{amount} 元 / {points} 点, 尾号 {tail6}")
    return {"id": order_id, "order_no": order_no, "points": points}


def admin_orders(status=None, limit=200):
    sql = ("SELECT o.*, (SELECT COUNT(*) FROM woweb_order x WHERE x.status = 'approving') AS approving_count "
           "FROM woweb_order o")
    params = []
    if status:
        sql += " WHERE o.status = ?"
        params.append(status)
    sql += " ORDER BY CASE o.status WHEN 'approving' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END, o.id DESC LIMIT ?"
    params.append(limit)
    with site_db.connection() as db:
        rows = db.execute(sql, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def admin_order_stats():
    """Recharge totals for the admin dashboard (approved orders only)."""
    with site_db.connection() as db:
        row = db.execute(
            """
            SELECT
                COUNT(*) AS total_orders,
                COALESCE(SUM(amount_yuan), 0) AS total_yuan,
                COALESCE(SUM(points), 0) AS total_points,
                COALESCE(SUM(CASE WHEN date(created_at) = date('now', 'localtime') THEN amount_yuan ELSE 0 END), 0) AS today_yuan,
                COALESCE(SUM(CASE WHEN date(created_at) = date('now', 'localtime') THEN 1 ELSE 0 END), 0) AS today_orders,
                COALESCE(SUM(CASE WHEN strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now', 'localtime') THEN amount_yuan ELSE 0 END), 0) AS month_yuan,
                COALESCE(SUM(CASE WHEN strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now', 'localtime') THEN 1 ELSE 0 END), 0) AS month_orders
            FROM woweb_order
            WHERE status = 'approved' AND amount_yuan > 0
            """
        ).fetchone()
        pending = db.execute(
            "SELECT COUNT(*) FROM woweb_order WHERE status IN ('pending', 'approving')"
        ).fetchone()[0]
    result = {key: int(value or 0) for key, value in dict(row).items()}
    result["pending"] = int(pending or 0)
    return result


def approve_order(order_id, operator, ip):
    """Credit the account once; safe against double clicks and crashes."""
    import pymysql

    with site_db.connection() as db:
        order = db.execute("SELECT * FROM woweb_order WHERE id = ?", (order_id,)).fetchone()
        if not order:
            raise LoginError("订单不存在。", 404)
        if order["status"] not in ("pending", "approving"):
            raise LoginError(f"订单当前状态为 {order['status']}，不能入账。", 409)
        before = points_raw(order["account_id"])
        changed = db.execute(
            "UPDATE woweb_order SET status = 'approving', reviewer = ?, reviewed_at = datetime('now','localtime'), "
            "dp_before = ? WHERE id = ? AND status IN ('pending','approving')",
            (operator, before, order_id),
        ).rowcount
        if changed != 1:
            raise LoginError("订单已被处理。", 409)

    options = auth_configuration(REALMS["mop"])
    if options is None:
        with site_db.connection() as db:
            db.execute("UPDATE woweb_order SET status = 'pending' WHERE id = ?", (order_id,))
        raise LoginError("点数服务暂不可用。", 503)
    try:
        with pymysql.connect(**options) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE account SET dp = dp + %s WHERE id = %s",
                    (order["dp_delta"], order["account_id"]),
                )
                if cursor.rowcount != 1:
                    raise LoginError("账号不存在。", 404)
            connection.commit()
    except Exception:
        with site_db.connection() as db:
            db.execute("UPDATE woweb_order SET status = 'pending' WHERE id = ?", (order_id,))
        raise

    after = before + order["dp_delta"]
    with site_db.connection() as db:
        db.execute(
            "UPDATE woweb_order SET status = 'approved', dp_after = ? WHERE id = ?",
            (after, order_id),
        )
    site_db.audit("order_approve", actor=operator, ip=ip, target=str(order_id),
                  detail=f"+{order['points']} 点, {before} -> {after}")
    return {"id": order_id, "points": order["points"], "dp_before": before, "dp_after": after}


def reconcile_order(order_id, operator, ip):
    """Reset a stuck 'approving' order after a crash between the two writes."""
    with site_db.connection() as db:
        order = db.execute("SELECT * FROM woweb_order WHERE id = ?", (order_id,)).fetchone()
        if not order or order["status"] != "approving":
            raise LoginError("只有「处理中」的订单需要核对。", 409)
        current = points_raw(order["account_id"])
        before = order["dp_before"] if order["dp_before"] is not None else 0
        expected = before + order["dp_delta"]
        if current == expected:
            db.execute(
                "UPDATE woweb_order SET status = 'approved', dp_after = ? WHERE id = ?",
                (current, order_id),
            )
            site_db.audit("order_reconcile", actor=operator, ip=ip, target=str(order_id),
                          detail=f"已入账，确认 {before} -> {current}")
            return {"result": "already_credited", "dp": current}
        if current == before:
            db.execute("UPDATE woweb_order SET status = 'pending' WHERE id = ?", (order_id,))
            site_db.audit("order_reconcile", actor=operator, ip=ip, target=str(order_id),
                          detail=f"未入账，退回待审核（当前 {current}）")
            return {"result": "not_credited", "dp": current}
        site_db.audit("order_reconcile", actor=operator, ip=ip, target=str(order_id),
                      detail=f"点数不符：期望 {expected}，实际 {current}")
        return {"result": "mismatch", "expected": expected, "dp": current}


def reject_order(order_id, operator, ip, note=""):
    with site_db.connection() as db:
        order = db.execute("SELECT * FROM woweb_order WHERE id = ?", (order_id,)).fetchone()
        if not order or order["status"] not in ("pending", "approving"):
            raise LoginError("只能拒绝待审核或处理中的订单。", 409)
        db.execute(
            "UPDATE woweb_order SET status = 'rejected', reviewer = ?, "
            "reviewed_at = datetime('now','localtime'), note = ? WHERE id = ?",
            (operator, str(note or "")[:200], order_id),
        )
    site_db.audit("order_reject", actor=operator, ip=ip, target=str(order_id), detail=str(note or ""))
    return {"id": order_id}


def revert_order(order_id, operator, ip, note=""):
    """Undo an approved order: take the points back (never below zero)."""
    import pymysql

    with site_db.connection() as db:
        order = db.execute("SELECT * FROM woweb_order WHERE id = ?", (order_id,)).fetchone()
        if not order or order["status"] != "approved":
            raise LoginError("只能撤销已通过的订单。", 409)

    options = auth_configuration(REALMS["mop"])
    if options is None:
        raise LoginError("点数服务暂不可用。", 503)
    with pymysql.connect(**options) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT dp FROM account WHERE id = %s FOR UPDATE", (order["account_id"],))
            row = cursor.fetchone()
            if not row:
                raise LoginError("账号不存在。", 404)
            current = int(row[0])
            if current < order["dp_delta"]:
                raise LoginError("账号当前点数不足，无法撤销。", 409)
            cursor.execute(
                "UPDATE account SET dp = dp - %s WHERE id = %s",
                (order["dp_delta"], order["account_id"]),
            )
        connection.commit()

    with site_db.connection() as db:
        db.execute(
            "UPDATE woweb_order SET status = 'reverted', dp_after = ?, note = ? WHERE id = ?",
            (current - order["dp_delta"], str(note or "")[:200], order_id),
        )
    site_db.audit("order_revert", actor=operator, ip=ip, target=str(order_id),
                  detail=f"-{order['points']} 点, {current} -> {current - order['dp_delta']}")
    return {"id": order_id, "dp": current - order["dp_delta"]}

# --------------------------------------------------- 三期：排行榜与商城目录

_LEADER_CACHE = {"at": 0.0, "data": None}
_STORE_CACHE = {"at": 0.0, "data": None}
_LEADER_TTL = 120
_STORE_TTL = 600


def _stats_query(sql, params=()):
    options = stats_configuration()
    if options is None:
        return []
    import pymysql

    with pymysql.connect(**options) as connection:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(sql, params)
            return list(cursor.fetchall())


def leaderboards():
    """等级、游戏时长、公会三个榜单（只读，排除机器人账号）。"""
    now = time.time()
    if _LEADER_CACHE["data"] is not None and now - _LEADER_CACHE["at"] < _LEADER_TTL:
        return _LEADER_CACHE["data"]

    level = _stats_query(
        "SELECT c.name, c.level, c.race, c.class, c.gender, c.online, c.totaltime "
        "FROM characters.characters c JOIN auth.account a ON a.id = c.account "
        "WHERE a.username NOT LIKE 'RNDBOT%%' "
        "ORDER BY c.level DESC, c.totaltime DESC LIMIT 100"
    )
    playtime = _stats_query(
        "SELECT c.name, c.level, c.race, c.class, c.gender, c.online, c.totaltime "
        "FROM characters.characters c JOIN auth.account a ON a.id = c.account "
        "WHERE a.username NOT LIKE 'RNDBOT%%' AND c.totaltime > 0 "
        "ORDER BY c.totaltime DESC LIMIT 100"
    )
    guilds = _stats_query(
        "SELECT g.name, COUNT(gm.guid) AS members, MAX(c.level) AS top_level, "
        "       SUM(c.online = 1) AS online "
        "FROM characters.guild g "
        "JOIN characters.guild_member gm ON gm.guildid = g.guildid "
        "LEFT JOIN characters.characters c ON c.guid = gm.guid "
        "GROUP BY g.guildid, g.name "
        "HAVING members > 0 "
        "ORDER BY members DESC, top_level DESC LIMIT 100"
    )
    data = {"level": level, "playtime": playtime, "guilds": guilds,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    _LEADER_CACHE["at"], _LEADER_CACHE["data"] = now, data
    return data


def store_catalog():
    """商城目录：分类 + 商品（只读）。"""
    now = time.time()
    if _STORE_CACHE["data"] is not None and now - _STORE_CACHE["at"] < _STORE_TTL:
        return _STORE_CACHE["data"]

    groups = _stats_query(
        "SELECT id, idx, name, icon, type FROM world.battle_pay_group ORDER BY idx, id"
    )
    entries = _stats_query(
        "SELECT e.id AS entry_id, e.productId AS product_id, e.groupId AS group_id, "
        "       e.title AS entry_title, p.title AS product_title, p.price, p.discount, p.type "
        "FROM world.battle_pay_entry e "
        "JOIN world.battle_pay_product p ON p.id = e.productId "
        "ORDER BY e.groupId, CASE WHEN p.id BETWEEN 1 AND 4 THEN 0 ELSE 1 END, "
        "       ROUND(p.price * (100 - p.discount) / 100), p.id"
    )
    by_group = {}
    for row in entries:
        by_group.setdefault(row["group_id"], []).append(row)
    catalog = []
    for group in groups:
        items = by_group.get(group["id"], [])
        if not items:
            continue
        catalog.append({
            "id": group["id"],
            "name": group["name"],
            "type": group["type"],
            "items": items,
        })
    data = {"groups": catalog, "total": len(entries),
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    _STORE_CACHE["at"], _STORE_CACHE["data"] = now, data
    return data

# --------------------------------------------------- 四期：改密码与登录记录

_PASSWORD_CHARS = re.compile(r"^[!-~]{8,16}$")


def record_login(account_id, username, realm, ip, agent, ok=True):
    with site_db.connection() as db:
        db.execute(
            "INSERT INTO woweb_login (account_id, username, realm, ip, agent, ok) VALUES (?, ?, ?, ?, ?, ?)",
            (account_id, username, realm, ip, (agent or "")[:200], 1 if ok else 0),
        )
        db.execute(
            "DELETE FROM woweb_login WHERE account_id = ? AND id NOT IN "
            "(SELECT id FROM woweb_login WHERE account_id = ? ORDER BY id DESC LIMIT 50)",
            (account_id, account_id),
        )


def login_history(account_id, limit=10):
    with site_db.connection() as db:
        rows = db.execute(
            "SELECT ip, agent, ok, at FROM woweb_login WHERE account_id = ? ORDER BY id DESC LIMIT ?",
            (account_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def game_last_login(account_id):
    """auth.account.last_login / last_ip (single value, no history)."""
    options = auth_configuration(REALMS["mop"])
    if options is None:
        return {}
    import pymysql

    try:
        with pymysql.connect(**options) as connection:
            with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute(
                    "SELECT DATE_FORMAT(last_login, '%%Y-%%m-%%d %%H:%%i:%%s') AS last_login, last_ip "
                    "FROM account WHERE id = %s",
                    (account_id,),
                )
                return cursor.fetchone() or {}
    except Exception:  # noqa: BLE001
        return {}


def change_password(session, old_password, new_password, keep_token=None):
    """Re-authenticate, then rewrite the SRP6 pair (and the SHA-1 fallback)."""
    if not isinstance(new_password, str) or not _PASSWORD_CHARS.match(new_password):
        raise LoginError("新密码须为 8–16 位英文字母、数字或符号，不能包含空格。", 400)
    if new_password.upper() == (old_password or "").upper():
        raise LoginError("新密码不能与旧密码相同。", 400)
    if not verify_password(session["realm"], session["username"], old_password):
        raise LoginError("当前密码不正确。", 403)

    from .accounts import mop_credentials, password_digest

    salt_hex, verifier_hex = mop_credentials(session["username"], new_password.upper())
    digest = password_digest(session["username"], new_password.upper()).hex().upper()
    options = auth_configuration(REALMS[session["realm"]])
    if options is None:
        raise LoginError("该版本暂未开放。", 503)
    import pymysql

    with pymysql.connect(**options) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE account SET s = %s, v = %s, sha_pass_hash = %s WHERE id = %s",
                (salt_hex, verifier_hex, digest, session["account_id"]),
            )
            if cursor.rowcount != 1:
                raise LoginError("账号不存在。", 404)
        connection.commit()

    # 保留当前会话，其他设备上的会话作废
    keep = sha256(keep_token.encode()).hexdigest() if keep_token else ""
    with site_db.connection() as db:
        if keep:
            db.execute(
                "DELETE FROM woweb_session WHERE account_id = ? AND token_hash <> ?",
                (session["account_id"], keep),
            )
        else:
            db.execute("DELETE FROM woweb_session WHERE account_id = ?", (session["account_id"],))
    site_db.audit("password_change", actor=session["username"], target=str(session["account_id"]))
    return {"ok": True}


def logout_others(session):
    with site_db.connection() as db:
        db.execute("DELETE FROM woweb_session WHERE account_id = ?", (session["account_id"],))
    site_db.audit("logout_all", actor=session["username"], target=str(session["account_id"]))
    return {"ok": True}

# ------------------------------------------------------- 五期：BUG 反馈

BUG_CATEGORIES = {
    "quest": "任务",
    "dungeon": "副本 / 团本",
    "class": "职业 / 技能",
    "item": "物品 / 装备",
    "npc": "NPC / 怪物",
    "store": "商城 / 充值",
    "client": "客户端 / 界面",
    "other": "其他",
}
BUG_STATUS = {
    "pending": "待处理",
    "in_progress": "处理中",
    "fixed": "已修复",
    "wontfix": "无法复现",
    "closed": "已关闭",
}


BUG_IMAGE_DIR = site_db.DATA_DIR / "bug-images"

# 公开议题与留言：只要求账号下有 10 级以上角色，其他不限
BUG_COMMENT_MIN_LEVEL = 10
BUG_COMMENT_MAX = 500
BUG_IMAGE_BYTES = 2 * 1024 * 1024


def _save_image(stem, data_url):
    """Accept a data:image/...;base64 payload, return the stored file name."""
    if not data_url:
        return None
    text = str(data_url)
    if not text.startswith("data:image/"):
        raise LoginError("截图格式不正确。", 400)
    header, _, encoded = text.partition(",")
    if ";base64" not in header:
        raise LoginError("截图格式不正确。", 400)
    import base64

    try:
        blob = base64.b64decode(encoded, validate=True)
    except Exception:  # noqa: BLE001
        raise LoginError("截图数据损坏，请重新选择。", 400)
    if len(blob) > BUG_IMAGE_BYTES:
        raise LoginError("截图不能超过 2 MB，请压缩后再传。", 400)
    if blob[:3] == b"\xff\xd8\xff":
        suffix = "jpg"
    elif blob[:8] == b"\x89PNG\r\n\x1a\n":
        suffix = "png"
    elif blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        suffix = "webp"
    else:
        raise LoginError("只支持 JPG / PNG / WebP 截图。", 400)
    BUG_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    path = BUG_IMAGE_DIR / f"{stem}.{suffix}"
    path.write_bytes(blob)
    return path.name


def save_bug_image(bug_id, data_url):
    """Screenshot for a bug report (file name <bug_id>.<ext>)."""
    return _save_image(str(bug_id), data_url)


def save_comment_image(comment_id, data_url):
    """Screenshot attached to a public comment (file name c<comment_id>.<ext>)."""
    return _save_image(f"c{comment_id}", data_url)


def create_bug(session, category, title, detail, character="", contact="", image=None, gm_level=0):
    if gm_level < ADMIN_GM_LEVEL and max_character_level(session["account_id"]) < BUG_COMMENT_MIN_LEVEL:
        raise LoginError(f"提交反馈需要在游戏里有 {BUG_COMMENT_MIN_LEVEL} 级以上的角色。", 403)
    category = str(category or "").strip()
    if category not in BUG_CATEGORIES:
        raise LoginError("请选择问题分类。", 400)
    title = str(title or "").strip()
    if not 4 <= len(title) <= 60:
        raise LoginError("标题须为 4–60 个字。", 400)
    detail = str(detail or "").strip()
    if not 10 <= len(detail) <= 2000:
        raise LoginError("详细描述须为 10–2000 个字。", 400)
    character = str(character or "").strip()[:24]
    if not character:
        raise LoginError("请选择相关角色。", 400)
    if character not in {row["name"] for row in characters(session["account_id"])}:
        raise LoginError("请选择你账号下的角色。", 400)
    contact = str(contact or "").strip()[:40]

    with site_db.connection() as db:
        cursor = db.execute(
            "INSERT INTO woweb_bug (account_id, username, category, title, detail, character, contact) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session["account_id"], session["username"], category, title, detail, character, contact),
        )
        bug_id = cursor.lastrowid
        stored = save_bug_image(bug_id, image)
        if stored:
            db.execute("UPDATE woweb_bug SET image = ? WHERE id = ?", (stored, bug_id))
    site_db.audit("bug_create", actor=session["username"], target=str(bug_id), detail=category)
    return {"id": bug_id}


def my_bugs(account_id, limit=20):
    with site_db.connection() as db:
        rows = db.execute(
            "SELECT id, category, title, status, admin_note, created_at, updated_at, image "
            "FROM woweb_bug WHERE account_id = ? ORDER BY id DESC LIMIT ?",
            (account_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def max_character_level(account_id):
    """Highest character level on the account (0 when the stats DB is unreadable)."""
    options = stats_configuration()
    if options is None:
        return 0
    import pymysql

    try:
        with pymysql.connect(**options) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT MAX(level) FROM characters.characters WHERE account = %s",
                    (account_id,),
                )
                row = cursor.fetchone()
                return int(row[0]) if row and row[0] is not None else 0
    except Exception:  # noqa: BLE001 - never break the public list on statistics
        return 0


def default_character(account_id):
    """First character of the account (highest level, then name)."""
    rows = characters(account_id)
    return rows[0]["name"] if rows else ""


def can_comment(session, gm_level=0):
    """留言资格：管理员或账号下有 10 级以上角色。"""
    if gm_level >= ADMIN_GM_LEVEL:
        return True
    return max_character_level(session["account_id"]) >= BUG_COMMENT_MIN_LEVEL


def public_bugs(status=None, limit=None, bug_id=None):
    """Public issue list: every report with its comments, newest first."""
    sql = ("SELECT id, account_id, username, category, title, detail, character, status, "
           "       admin_note, created_at, updated_at, image FROM woweb_bug")
    params = []
    if bug_id is not None:
        sql += " WHERE id = ?"
        params.append(bug_id)
    elif status and status in BUG_STATUS:
        sql += " WHERE status = ?"
        params.append(status)
    sql += " ORDER BY id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    comments = {}
    with site_db.connection() as db:
        bugs = [dict(row) for row in db.execute(sql, tuple(params))]
        ids = [bug["id"] for bug in bugs]
        if ids:
            marks = ",".join("?" * len(ids))
            rows = db.execute(
                "SELECT id, bug_id, username, character, body, image, created_at "
                f"FROM woweb_bug_comment WHERE bug_id IN ({marks}) ORDER BY bug_id, id",
                tuple(ids),
            ).fetchall()
            for row in rows:
                comments.setdefault(row["bug_id"], []).append(dict(row))
    for bug in bugs:
        bug["comments"] = comments.get(bug["id"], [])
        for comment in bug["comments"]:
            image = comment.pop("image", None)
            comment["image_url"] = f"/api/bugs/comment-image?id={comment['id']}" if image else None
        bug["comment_count"] = len(bug["comments"])
        bug["image_url"] = f"/api/bugs/image?id={bug['id']}" if bug.get("image") else None
        bug.pop("image", None)
    return bugs


def add_bug_comment(session, bug_id, body, character="", gm_level=0, image=None):
    """Add a public reply to an issue; requires a level 10+ character."""
    try:
        bug_id = int(bug_id)
    except (TypeError, ValueError):
        raise LoginError("反馈编号不合法。", 400)
    if not can_comment(session, gm_level):
        raise LoginError(f"留言需要在游戏里有 {BUG_COMMENT_MIN_LEVEL} 级以上的角色。", 403)
    body = str(body or "").strip()
    if not 2 <= len(body) <= BUG_COMMENT_MAX:
        raise LoginError(f"留言须为 2–{BUG_COMMENT_MAX} 个字。", 400)
    character = str(character or "").strip()[:24]
    with site_db.connection() as db:
        bug = db.execute("SELECT id FROM woweb_bug WHERE id = ?", (bug_id,)).fetchone()
        if not bug:
            raise LoginError("反馈不存在。", 404)
        cursor = db.execute(
            "INSERT INTO woweb_bug_comment (bug_id, account_id, username, character, body) "
            "VALUES (?, ?, ?, ?, ?)",
            (bug_id, session["account_id"], session["username"], character, body),
        )
        comment_id = cursor.lastrowid
        stored = save_comment_image(comment_id, image)
        if stored:
            db.execute("UPDATE woweb_bug_comment SET image = ? WHERE id = ?", (stored, comment_id))
    site_db.audit("bug_comment", actor=session["username"], target=str(bug_id),
                  detail=str(comment_id))
    return {"id": comment_id, "bug_id": bug_id}


def admin_bugs(status=None, limit=200):
    sql = "SELECT * FROM woweb_bug"
    params = []
    if status:
        sql += " WHERE status = ?"
        params.append(status)
    sql += (" ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END, "
            "id DESC LIMIT ?")
    params.append(limit)
    with site_db.connection() as db:
        rows = db.execute(sql, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def update_bug(bug_id, status, note, operator, ip=None):
    if status not in BUG_STATUS:
        raise LoginError("状态不合法。", 400)
    note = str(note or "").strip()[:500]
    with site_db.connection() as db:
        bug = db.execute("SELECT id, status FROM woweb_bug WHERE id = ?", (bug_id,)).fetchone()
        if not bug:
            raise LoginError("反馈不存在。", 404)
        db.execute(
            "UPDATE woweb_bug SET status = ?, admin_note = ?, updated_by = ?, "
            "updated_at = datetime('now','localtime') WHERE id = ?",
            (status, note, operator, bug_id),
        )
    site_db.audit("bug_update", actor=operator, ip=ip, target=str(bug_id),
                  detail=f"{bug['status']} -> {status}")
    return {"id": bug_id, "status": status}
