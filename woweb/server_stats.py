"""Read-only server statistics for the realm portal.

Everything here comes from the game databases through the low-privilege
``woweb_stats`` account: counts only, plus a short top-10 list. Bot accounts
(``RNDBOT*``) are excluded from the player-facing numbers so the page reflects
real players.
"""

import logging
import os
from threading import Lock
from time import monotonic

LOG = logging.getLogger(__name__)
TTL = 300
_CACHE = (0.0, None)
_LOCK = Lock()

TOTALS_SQL = """
SELECT
    COUNT(*) AS characters_total,
    SUM(c.online = 1) AS online_total,
    SUM(c.online = 1 AND a.username NOT LIKE 'RNDBOT%') AS online_player_chars,
    COUNT(DISTINCT CASE WHEN c.online = 1 AND a.username NOT LIKE 'RNDBOT%' THEN c.account END) AS online_players,
    SUM(a.username NOT LIKE 'RNDBOT%') AS player_characters
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
"""

TOP_PLAYERS_SQL = """
SELECT c.name, c.level, c.class, c.race, COALESCE(g.name, '')
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
LEFT JOIN characters.guild_member gm ON gm.guid = c.guid
LEFT JOIN characters.guild g ON g.guildid = gm.guildid
WHERE a.username NOT LIKE 'RNDBOT%'
ORDER BY c.level DESC, c.totaltime DESC, c.name
LIMIT 40
"""

TOP_GUILDS_SQL = """
SELECT g.name, COUNT(*) AS members
FROM characters.guild g
JOIN characters.guild_member gm ON gm.guildid = g.guildid
JOIN characters.characters c ON c.guid = gm.guid
JOIN auth.account a ON a.id = c.account
WHERE a.username NOT LIKE 'RNDBOT%'
GROUP BY g.guildid, g.name
ORDER BY members DESC, g.name
LIMIT 5
"""


def configuration():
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
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": "characters",
        "charset": "utf8mb4",
        "connect_timeout": 4,
        "read_timeout": 5,
        "write_timeout": 5,
        "autocommit": True,
        "binary_prefix": True,
    }


def collect(options):
    import pymysql

    with pymysql.connect(**options) as db:
        with db.cursor() as sql:
            sql.execute(TOTALS_SQL)
            characters, online_total, online_player_chars, online_players, player_characters = sql.fetchone()
            sql.execute("SELECT COUNT(*) FROM auth.account")
            accounts = sql.fetchone()[0]
            sql.execute("SELECT COUNT(*) FROM characters.guild")
            guilds = sql.fetchone()[0]
            sql.execute(TOP_PLAYERS_SQL)
            players = sql.fetchall()
            sql.execute(TOP_GUILDS_SQL)
            guild_rows = sql.fetchall()

    return {
        "accounts": int(accounts),
        "characters": int(characters),
        "player_characters": int(player_characters or 0),
        "guilds": int(guilds),
        "online_players": int(online_players or 0),
        "online_player_chars": int(online_player_chars or 0),
        "online_total": int(online_total or 0),
        # One logged-in account is one human; every further character of that
        # account (own alt bots) plus all RNDBOT summons count as bots.
        "online_bots": int(online_total or 0) - int(online_players or 0),
        "top_players": [
            {"name": name, "level": int(level), "class_id": int(class_id), "race_id": int(race_id), "guild": guild or ""}
            for name, level, class_id, race_id, guild in players
        ],
        "top_guilds": [{"name": name, "members": int(members)} for name, members in guild_rows],
    }


def server_stats():
    global _CACHE

    now = monotonic()
    expires, cached = _CACHE
    if cached is not None and now < expires:
        return cached

    if not _LOCK.acquire(blocking=False):
        return cached or {}

    try:
        options = configuration()
        if options is None:
            return cached or {}
        try:
            data = collect(options)
        except Exception as error:  # noqa: BLE001 - keep the page usable on DB hiccups
            LOG.warning("Server statistics unavailable (%s)", type(error).__name__)
            return cached or {}
        _CACHE = (now + TTL, data)
        return data
    finally:
        _LOCK.release()
