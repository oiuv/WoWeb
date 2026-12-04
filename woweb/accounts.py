"""Write accounts to the matching game's authentication database."""

from dataclasses import dataclass
from hashlib import sha1
import os
import re
from secrets import token_bytes

SRP_MODULUS = int("894B645E89E1535BBDAD5B8B290650530801B18EBFBF5E8FAB3C82872A3E9BB7", 16)


@dataclass(frozen=True)
class Realm:
    code: str
    build: int
    expansion: int


REALMS = {
    "wotlk": Realm("wotlk", 12340, 2),
    "mop": Realm("mop", 18414, 4),
}


class RegistrationError(Exception):
    def __init__(self, status, message, field=None):
        super().__init__(message)
        self.status, self.field = status, field


def validate(data):
    if not isinstance(data, dict):
        raise RegistrationError(400, "提交内容格式有误。")
    realm = data.get("realm")
    if not isinstance(realm, str) or realm not in REALMS:
        raise RegistrationError(400, "请选择游戏版本。", "realm")
    username = data.get("username")
    if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9]{5,12}", username):
        raise RegistrationError(400, "游戏账号须为 5–12 位英文字母或数字。", "username")
    normalized_name = username.upper()
    reserved = os.getenv(f"WOWEB_{realm.upper()}_RESERVED_PREFIXES", "rndbot")
    prefixes = tuple(prefix.strip().upper() for prefix in reserved.split(",") if prefix.strip())
    if normalized_name.startswith(prefixes):
        raise RegistrationError(400, "这个账号名称为服务器保留，请换一个。", "username")
    password = data.get("password")
    if not isinstance(password, str) or not re.fullmatch(r"[!-~]{8,16}", password):
        raise RegistrationError(400, "密码须为 8–16 位英文字母、数字或符号，不能包含空格。", "password")
    if data.get("confirmation") != password:
        raise RegistrationError(400, "两次输入的密码不一致。", "confirmation")
    email = data.get("email")
    if not isinstance(email, str) or (
        len(email) > 64 or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", email)
    ):
        raise RegistrationError(400, "请填写有效邮箱，最多 64 个字符。", "email")
    return REALMS[realm], normalized_name, password.upper(), email.upper()


def password_digest(username, password):
    return sha1(f"{username}:{password}".encode("ascii")).digest()


def srp_verifier(digest, salt):
    # AzerothCore stores both the SHA-1 exponent and the SRP result in little-endian order.
    exponent = int.from_bytes(sha1(salt + digest).digest(), "little")
    return pow(7, exponent, SRP_MODULUS).to_bytes(32, "little")


def mop_credentials(username, password):
    """Titan/Trinity 5.4.8 SRP6 pair for the `s` / `v` columns.

    The salt is stored reversed (little-endian) and the verifier as big-endian
    hex, matching what the authserver computes in AuthSession::SetVSFields.
    Verified against an existing working account before use.
    """
    salt = token_bytes(32)
    digest = password_digest(username, password)
    exponent = int.from_bytes(sha1(salt + digest).digest(), "little")
    verifier = pow(7, exponent, SRP_MODULUS).to_bytes(32, "big")
    return salt[::-1].hex().upper(), verifier.hex().upper()


def configuration(realm):
    prefix = f"WOWEB_{realm.code.upper()}_DB_"
    env = {key: os.getenv(prefix + key) for key in ("HOST", "PORT", "USER", "PASSWORD", "NAME", "SSL_CA")}
    if not all(env[key] for key in ("HOST", "USER", "PASSWORD", "NAME")):
        return None
    options = {
        "host": env["HOST"], "port": int(env["PORT"] or 3306),
        "user": env["USER"], "password": env["PASSWORD"], "database": env["NAME"],
        "charset": "utf8mb4", "connect_timeout": 4, "read_timeout": 5, "write_timeout": 5,
        "autocommit": False, "binary_prefix": True,
    }
    if env["SSL_CA"]:
        options.update(ssl_ca=env["SSL_CA"], ssl_verify_cert=True, ssl_verify_identity=True)
    return options


def register(realm, username, password, email):
    options = configuration(realm)
    if options is None:
        raise RegistrationError(503, "该版本暂未开放注册，请稍后再试。")

    import pymysql

    digest = password_digest(username, password)
    try:
        with pymysql.connect(**options) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT id FROM realmlist WHERE gamebuild = %s ORDER BY id", (realm.build,))
                realms = cursor.fetchall()
                if not realms:
                    raise RegistrationError(503, "该版本暂未开放注册，请稍后再试。")

                if realm.code == "wotlk":
                    salt = token_bytes(32)
                    cursor.execute(
                        "INSERT INTO account (username, salt, verifier, expansion, reg_mail, email) "
                        "VALUES (%s, %s, %s, %s, %s, %s)",
                        (username, salt, srp_verifier(digest, salt), realm.expansion, email, email),
                    )
                else:
                    salt_hex, verifier_hex = mop_credentials(username, password)
                    cursor.execute(
                        "INSERT INTO account (username, s, v, sha_pass_hash, expansion, email) "
                        "VALUES (%s, %s, %s, %s, %s, %s)",
                        (username, salt_hex, verifier_hex, digest.hex().upper(), realm.expansion, email),
                    )

                account_id = cursor.lastrowid
                cursor.executemany(
                    "INSERT INTO realmcharacters (realmid, acctid, numchars) VALUES (%s, %s, 0)",
                    [(realm_id, account_id) for (realm_id,) in realms],
                )
            connection.commit()
    except pymysql.err.IntegrityError as error:
        if error.args and error.args[0] == 1062:
            raise RegistrationError(409, "这个账号已在所选版本注册。", "username") from None
        raise
    return account_id
