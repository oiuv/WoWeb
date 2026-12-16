"""Read-only server statistics for the realm portal.

Everything here comes from the game databases through the low-privilege
``woweb_stats`` account: counts only, plus a short top-10 list. Bot accounts
(``RNDBOT*``) are excluded from the player-facing numbers so the page reflects
real players.
"""

import logging
import os
import struct
from pathlib import Path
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
SELECT c.name, c.level, c.class, c.race
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
WHERE a.username NOT LIKE 'RNDBOT%'
ORDER BY c.level DESC, c.totaltime DESC, c.name
LIMIT 40
"""

PLAYTIME_TOTALS_SQL = """
SELECT
    COUNT(*) AS characters_played,
    COALESCE(SUM(c.totaltime), 0) AS total_seconds,
    COALESCE(MAX(c.totaltime), 0) AS max_seconds
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
WHERE a.username NOT LIKE 'RNDBOT%' AND c.totaltime > 0
"""

TOP_PLAYTIME_SQL = """
SELECT c.name, c.level, c.race, c.class, c.totaltime
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
WHERE a.username NOT LIKE 'RNDBOT%' AND c.totaltime > 0
ORDER BY c.totaltime DESC
LIMIT 20
"""

CLASS_DISTRIBUTION_SQL = """
SELECT c.class, COUNT(*) AS characters
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
WHERE a.username NOT LIKE 'RNDBOT%'
GROUP BY c.class
ORDER BY characters DESC
"""

RACE_DISTRIBUTION_SQL = """
SELECT CASE WHEN c.race IN (24, 25, 26) THEN 24 ELSE c.race END AS race_id,
       COUNT(*) AS characters
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
WHERE a.username NOT LIKE 'RNDBOT%'
GROUP BY race_id
ORDER BY characters DESC
"""

FACTION_DISTRIBUTION_SQL = """
SELECT CASE
    WHEN c.race IN (1, 3, 4, 7, 11, 22, 25) THEN 'alliance'
    WHEN c.race IN (2, 5, 6, 8, 9, 10, 26) THEN 'horde'
    ELSE 'neutral' END AS faction,
    COUNT(*) AS characters,
    SUM(c.online = 1) AS online
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
WHERE a.username NOT LIKE 'RNDBOT%'
  AND c.race IN (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 22, 24, 25, 26)
GROUP BY faction
"""

LEVEL_BUCKETS_SQL = """
SELECT CASE
    WHEN c.level >= 90 THEN '90 级（满级）'

    WHEN c.level >= 80 THEN '80-89 级'
    WHEN c.level >= 60 THEN '60-79 级'
    WHEN c.level >= 30 THEN '30-59 级'
    WHEN c.level >= 10 THEN '10-29 级'
    ELSE '1-9 级' END AS bucket,
    COUNT(*) AS characters
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
WHERE a.username NOT LIKE 'RNDBOT%'
GROUP BY bucket
ORDER BY MIN(c.level) DESC
"""

ACTIVE_7D_SQL = """
SELECT COUNT(*) FROM auth.account
WHERE username NOT LIKE 'RNDBOT%' AND last_login > UNIX_TIMESTAMP() - 7 * 86400
"""

NEW_ACCOUNTS_7D_SQL = """
SELECT COUNT(*) FROM auth.account
WHERE username NOT LIKE 'RNDBOT%' AND joindate > UNIX_TIMESTAMP() - 7 * 86400
"""

TOP_GUILDS_SQL = """
SELECT g.name, COUNT(*) AS members,
       SUM(CASE WHEN a.username LIKE 'RNDBOT%' THEN 1 ELSE 0 END) AS bot_members
FROM characters.guild g
JOIN characters.guild_member gm ON gm.guildid = g.guildid
JOIN characters.characters c ON c.guid = gm.guid
JOIN auth.account a ON a.id = c.account
GROUP BY g.guildid, g.name
ORDER BY members DESC, g.name
LIMIT 10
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
            sql.execute(PLAYTIME_TOTALS_SQL)
            playtime_characters, playtime_total_seconds, playtime_max_seconds = sql.fetchone()
            sql.execute(TOP_PLAYTIME_SQL)
            playtime_rows = sql.fetchall()
            sql.execute(CLASS_DISTRIBUTION_SQL)
            class_rows = sql.fetchall()
            sql.execute(RACE_DISTRIBUTION_SQL)
            race_rows = sql.fetchall()
            sql.execute(FACTION_DISTRIBUTION_SQL)
            faction_rows = sql.fetchall()
            sql.execute(LEVEL_BUCKETS_SQL)
            level_rows = sql.fetchall()
            sql.execute(ACTIVE_7D_SQL)
            active_7d = sql.fetchone()[0]
            sql.execute(NEW_ACCOUNTS_7D_SQL)
            new_accounts_7d = sql.fetchone()[0]

    counts = {label: int(characters) for label, characters in level_rows}
    factions = {name: {"characters": 0, "online": 0} for name in ("alliance", "horde", "neutral")}
    for faction, faction_characters, faction_online in faction_rows:
        if faction in factions:
            factions[faction] = {
                "characters": int(faction_characters or 0),
                "online": int(faction_online or 0),
            }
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
            {"name": name, "level": int(level), "class_id": int(class_id), "race_id": int(race_id)}
            for name, level, class_id, race_id in players
        ],
        "top_guilds": [{"name": name, "members": int(members), "bots": int(bots)} for name, members, bots in guild_rows],
        # totaltime is the server's own per-character playtime counter (seconds).
        # Only existing columns are read; nothing is stored.
        "playtime_characters": int(playtime_characters or 0),
        "playtime_total_hours": int(int(playtime_total_seconds or 0) / 3600),
        "playtime_avg_hours": round(int(playtime_total_seconds or 0) / 3600 / max(int(playtime_characters or 0), 1), 1),
        "playtime_max_hours": round(int(playtime_max_seconds or 0) / 3600, 1),
        "active_accounts_7d": int(active_7d or 0),
        "new_accounts_7d": int(new_accounts_7d or 0),
        "class_distribution": [
            {"class_id": int(class_id), "count": int(characters)}
            for class_id, characters in class_rows
        ],
        "race_distribution": [
            {"race_id": int(race_id), "count": int(characters)}
            for race_id, characters in race_rows
        ],
        "factions": factions,
        "level_buckets": [
            {"label": label, "count": counts.get(label, 0)}
            for label in (
                "90 级（满级）", "80-89 级", "60-79 级",
                "30-59 级", "10-29 级", "1-9 级",
            )
        ],
        "top_playtime": [
            {"name": name, "level": int(level), "race_id": int(race_id), "class_id": int(class_id), "hours": round(int(total) / 3600, 1)}
            for name, level, race_id, class_id, total in playtime_rows
        ],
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
MAPS_ONLINE_SQL = """
SELECT c.zone,
       c.map,
       COUNT(DISTINCT c.account) AS players,
       COUNT(*) AS characters
FROM characters.characters c
JOIN auth.account a ON a.id = c.account
WHERE c.online = 1
GROUP BY c.zone, c.map
ORDER BY characters DESC
"""

MAPS_TTL = 45
_MAPS_CACHE = (0.0, None)
_MAPS_LOCK = Lock()
_DBC_CACHE = {"zones": None, "types": None}


def _dbc_dir():
    return Path(os.getenv("WOWEB_DBC_DIR") or r"D:\WOW\LoA-Pandaria-Server\Data\dbc")


def _load_dbc(name):
    """Read a WDBC file into (rows, string reader); returns (None, None) when missing."""
    try:
        data = (_dbc_dir() / name).read_bytes()
    except OSError:
        return None, None
    if len(data) < 20 or data[:4] != b"WDBC":
        return None, None
    records, fields, record_size, string_size = struct.unpack_from("<IIII", data, 4)
    str_start = 20 + records * record_size
    strings = data[str_start:str_start + string_size]

    def text(offset):
        if not offset or offset >= len(strings):
            return ""
        end = strings.find(b"\x00", offset)
        return strings[offset:end].decode("utf-8", "replace")

    rows = [struct.unpack_from(f"<{fields}I", data, 20 + i * record_size) for i in range(records)]
    return rows, text


def _zone_image_map():
    """WorldMapArea.AreaID -> WorldMapArea.ID, i.e. zone id -> /maps image id."""
    if _DBC_CACHE["zones"] is not None:
        return _DBC_CACHE["zones"]
    rows, _ = _load_dbc("WorldMapArea.dbc")
    mapping = {}
    if rows:
        for row in rows:
            image_id, _continent, area_id = row[0], row[1], row[2]
            mapping.setdefault(int(area_id), int(image_id))
    _DBC_CACHE["zones"] = mapping
    return mapping


def _map_instance_types():
    """Map.dbc: map id -> instance type (0 world, 1 dungeon, 2 raid, 3 battleground, ...)."""
    if _DBC_CACHE["types"] is not None:
        return _DBC_CACHE["types"]
    rows, _ = _load_dbc("Map.dbc")
    types = {}
    if rows:
        for row in rows:
            types[int(row[0])] = int(row[2])
    _DBC_CACHE["types"] = types
    return types


def collect_maps_online(options):
    import pymysql

    with pymysql.connect(**options) as db:
        with db.cursor() as sql:
            sql.execute(MAPS_ONLINE_SQL)
            rows = sql.fetchall()

    zones = _zone_image_map()
    maps = {}
    continents = {}
    total_players = 0
    total_characters = 0
    mapped_characters = 0

    for zone, map_id, players, characters in rows:
        players, characters = int(players), int(characters)
        total_players += players
        total_characters += characters

        continent_slot = continents.setdefault(str(int(map_id)), {"players": 0, "characters": 0})
        continent_slot["players"] += players
        continent_slot["characters"] += characters

        image_id = zones.get(int(zone))
        if image_id is None:
            continue
        mapped_characters += characters
        slot = maps.setdefault(str(image_id), {"players": 0, "characters": 0})
        slot["players"] += players
        slot["characters"] += characters

    return {
        "maps": maps,
        "continents": continents,
        "total_players": total_players,
        "total_characters": total_characters,
        "mapped_characters": mapped_characters,
    }


def maps_online():
    """Per-map online counts for the world-map page (short cache, live-ish)."""
    global _MAPS_CACHE

    now = monotonic()
    expires, cached = _MAPS_CACHE
    if cached is not None and now < expires:
        return cached
    if not _MAPS_LOCK.acquire(blocking=False):
        return cached or {"maps": {}, "total_players": 0, "total_characters": 0}

    try:
        options = configuration()
        if options is None:
            return cached or {"maps": {}, "total_players": 0, "total_characters": 0}
        try:
            data = collect_maps_online(options)
        except Exception as error:  # noqa: BLE001
            LOG.warning("Per-map online stats unavailable (%s)", type(error).__name__)
            return cached or {"maps": {}, "total_players": 0, "total_characters": 0}
        _MAPS_CACHE = (now + MAPS_TTL, data)
        return data
    finally:
        _MAPS_LOCK.release()
