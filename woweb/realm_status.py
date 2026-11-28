"""Read the login database and probe the configured game services."""

import logging
import os
import socket
from threading import Lock
from time import monotonic

from .accounts import REALMS, configuration

LOG = logging.getLogger(__name__)
STATUS_TTL = 20
REFRESH_LOCK = Lock()
snapshot = (0, {})


def database_options(realm):
    try:
        options = configuration(realm)
        return options if options and 1 <= options["port"] <= 65535 else None
    except ValueError:
        return None


def endpoint(value):
    host, separator, port = value.rpartition(":")
    host = host.strip().removeprefix("[").removesuffix("]")
    if not separator or not host:
        return None
    try:
        port = int(port)
    except ValueError:
        return None
    return (host, port) if 1 <= port <= 65535 else None


def probe(address):
    if address is None:
        return "unknown"
    try:
        # Windows can take just over two seconds to report a refused connection.
        with socket.create_connection(address, timeout=3):
            return "online"
    except ConnectionRefusedError:
        return "offline"
    except (OSError, UnicodeError):
        return "unknown"


def check_status(realm, options):
    if options is None:
        return "unknown"
    prefix = f"WOWEB_{realm.code.upper()}_"
    realm_id = os.getenv(prefix + "REALM_ID", "").strip()
    query = "SELECT flag FROM realmlist WHERE gamebuild = %s"
    params = (realm.build,)
    if realm_id:
        if not realm_id.isascii() or not realm_id.isdecimal():
            return "unknown"
        query += " AND id = %s"
        params += (realm_id,)

    try:
        import pymysql
    except ImportError:
        return "unknown"
    try:
        with pymysql.connect(**(options | {"connect_timeout": 2, "read_timeout": 2, "write_timeout": 2})) as db:
            with db.cursor() as sql:
                sql.execute(query + " LIMIT 2", params)
                rows = sql.fetchall()
    except (pymysql.MySQLError, OSError, ValueError) as error:
        LOG.warning("Could not read realm status for %s (%s)", realm.code, type(error).__name__)
        return "unknown"

    if len(rows) != 1:
        return "unknown"
    # Both cores use 0x02 for offline, and 0x01 also indicates an unavailable realm.
    if rows[0][0] & 0x03:
        return "offline"
    login = probe(endpoint(os.getenv(prefix + "AUTH_ENDPOINT", "")))
    world = probe(endpoint(os.getenv(prefix + "WORLD_ENDPOINT", "")))
    if "offline" in (login, world):
        return "offline"
    return "online" if login == world == "online" else "unknown"


def realm_statuses():
    global snapshot
    if monotonic() >= snapshot[0] and REFRESH_LOCK.acquire(blocking=False):
        try:
            if monotonic() >= snapshot[0]:
                statuses = {}
                for key, realm in REALMS.items():
                    options = database_options(realm)
                    statuses[key] = {"configured": options is not None, "status": check_status(realm, options)}
                snapshot = (monotonic() + STATUS_TTL, statuses)
        finally:
            REFRESH_LOCK.release()
    expires, statuses = snapshot
    if statuses and monotonic() < expires + STATUS_TTL:
        return statuses
    return {
        key: {"configured": database_options(realm) is not None, "status": "unknown"}
        for key, realm in REALMS.items()
    }
