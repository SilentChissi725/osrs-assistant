"""The linked accounts and their newest data. Only this program writes to the database."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

CODE_SECONDS = 600
# The Windows user name is in exportDirectory. The others say what the player does at this moment.
# The assistant does not need that, and it is private.
REMOVE = ("exportDirectory", "fps", "animation", "world", "gameState", "location", "status", "combat", "effects")
RSN = re.compile(r"[A-Za-z0-9 _-]{1,12}")

TABLES = """
CREATE TABLE IF NOT EXISTS codes (hash TEXT PRIMARY KEY, discord TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
  hash TEXT PRIMARY KEY, discord TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS accounts (
  key TEXT PRIMARY KEY, rsn TEXT NOT NULL, discord TEXT NOT NULL,
  taken INTEGER NOT NULL, received INTEGER NOT NULL, data BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS accounts_discord ON accounts (discord);
CREATE TABLE IF NOT EXISTS users (discord TEXT PRIMARY KEY, active TEXT);
CREATE TABLE IF NOT EXISTS hiscores (key TEXT PRIMARY KEY, asked INTEGER NOT NULL, data TEXT);
CREATE TABLE IF NOT EXISTS removed (discord TEXT NOT NULL, key TEXT NOT NULL, PRIMARY KEY (discord, key));
CREATE TABLE IF NOT EXISTS days (
  key TEXT NOT NULL, day TEXT NOT NULL, total_level INTEGER, total_xp INTEGER, wealth INTEGER, xp TEXT,
  PRIMARY KEY (key, day));
"""


class Refused(Exception):
    """The message goes to the player. `status` is the HTTP code."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def key_of(rsn: str) -> str:
    return " ".join(rsn.replace("\u00a0", " ").replace("_", " ").replace("-", " ").lower().split())


def _number(value: Any) -> int | None:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


class Accounts:
    def __init__(self, path: Path | str, clock: Callable[[], float] = time.time) -> None:
        self.clock = clock
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        if self.db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("the account database is damaged")
        # No WAL: the folder can be on an Unraid user share (risk R7).
        self.db.executescript("PRAGMA journal_mode = DELETE; PRAGMA synchronous = FULL; PRAGMA secure_delete = ON;" + TABLES)
        # The first version kept the time when a PC was online. Remove those times.
        if any(row["name"] == "seen" for row in self.db.execute("PRAGMA table_info(devices)")):
            self.db.execute("ALTER TABLE devices DROP COLUMN seen")

    def now(self) -> int:
        return int(self.clock())

    @contextmanager
    def _change(self) -> Iterator[None]:
        """All changes of one step, or none of them."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    # Link

    def new_code(self, discord: str) -> str:
        """A code for one use. A new code makes the old one of this player useless."""
        code = secrets.token_urlsafe(16)
        with self._change():
            self.db.execute("DELETE FROM codes WHERE discord = ? OR expires < ?", (discord, self.now()))
            self.db.execute("INSERT INTO codes VALUES (?, ?, ?)", (_hash(code), discord, self.now() + CODE_SECONDS))
        return code

    def pair(self, code: str) -> str:
        with self._change():
            row = self.db.execute(
                "DELETE FROM codes WHERE hash = ? AND expires >= ? RETURNING discord", (_hash(code), self.now())
            ).fetchone()
            if not row:
                raise Refused(403, "This link text is old or was used before. Type /register in Discord for a new one.")
            token = secrets.token_urlsafe(32)
            # The player links again, thus an account that they removed before can come back.
            self.db.execute("DELETE FROM removed WHERE discord = ?", (row["discord"],))
            self.db.execute("INSERT INTO devices VALUES (?, ?, ?)", (_hash(token), row["discord"], self.now()))
        return token

    def device(self, token: str) -> str:
        """The Discord user of an uploader."""
        row = self.db.execute("SELECT discord FROM devices WHERE hash = ?", (_hash(token),)).fetchone()
        if not row:
            raise Refused(401, "This PC is not linked. Type /register in Discord and link it again.")
        return row["discord"]

    # Data

    def save(self, discord: str, data: Any) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise Refused(400, "This is not data from the Account Data Exporter plugin.")
        version = str(data.get("schemaVersion", ""))
        if version.split(".")[0] != "1":
            raise Refused(422, "The plugin has a new data format that the assistant does not know yet. Tell the owner of the bot.")
        rsn = data.get("rsn")
        rsn = " ".join(rsn.replace("\u00a0", " ").split()) if isinstance(rsn, str) else ""
        if not RSN.fullmatch(rsn):
            raise Refused(400, "The data has no correct player name.")
        taken = _number(data.get("timestamp"))
        if not taken or taken <= 0:
            raise Refused(400, "The data has no time.")
        # A PC with a wrong clock must not block later data.
        taken = min(taken // 1000, self.now())
        data = {name: value for name, value in data.items() if name not in REMOVE}
        key = key_of(rsn)
        with self._change():
            old = self.db.execute("SELECT discord, taken FROM accounts WHERE key = ?", (key,)).fetchone()
            if old and old["discord"] != discord:
                raise Refused(409, f"{rsn} is linked to a different Discord user.")
            if self.db.execute("SELECT 1 FROM removed WHERE discord = ? AND key = ?", (discord, key)).fetchone():
                raise Refused(410, f"You unlinked {rsn}. To link it again, type /register in Discord.")
            if old and old["taken"] > taken:
                return {"rsn": rsn, "new": False, "stored": False}
            blob = gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
            self.db.execute(
                "INSERT INTO accounts VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (key) DO UPDATE SET "
                "rsn = excluded.rsn, taken = excluded.taken, received = excluded.received, data = excluded.data",
                (key, rsn, discord, taken, self.now(), blob),
            )
            self._save_day(key, taken, data)
        return {"rsn": rsn, "new": old is None, "stored": True}

    def _save_day(self, key: str, taken: int, data: dict[str, Any]) -> None:
        skills = data.get("skills")
        xp = {name: _number(s.get("xp")) for name, s in skills.items() if isinstance(s, dict)} if isinstance(skills, dict) else {}
        day = datetime.fromtimestamp(taken, timezone.utc).strftime("%Y-%m-%d")
        self.db.execute(
            "INSERT OR REPLACE INTO days VALUES (?, ?, ?, ?, ?, ?)",
            (key, day, _number(data.get("totalLevel")), _number(data.get("totalXp")),
             _number(data.get("knownAccountValueWithGeEstimate")), json.dumps(xp)),
        )

    # Questions from the bot

    def list(self, discord: str) -> list[dict[str, Any]]:
        active = self.active(discord)
        rows = self.db.execute("SELECT * FROM accounts WHERE discord = ? ORDER BY taken DESC", (discord,)).fetchall()
        return [self._summary(row, row["key"] == active) for row in rows]

    @staticmethod
    def _summary(row: sqlite3.Row, active: bool) -> dict[str, Any]:
        data = json.loads(gzip.decompress(row["data"]))
        bank, quests = data.get("bank"), data.get("quests")
        bank_seen = _number(bank.get("lastSeenTimestamp")) if isinstance(bank, dict) else None
        return {
            "rsn": row["rsn"], "active": active, "taken": row["taken"],
            "type": data.get("accountTypeName"), "total_level": _number(data.get("totalLevel")),
            "combat_level": _number(data.get("combatLevel")),
            "quests_finished": _number(quests.get("finished")) if isinstance(quests, dict) else None,
            "bank_seen": bank_seen // 1000 if bank_seen else None,
        }

    def active(self, discord: str) -> str | None:
        """The account that the player selected. If there is none, the one with the newest data."""
        row = self.db.execute(
            "SELECT a.key FROM accounts a LEFT JOIN users u ON u.discord = a.discord "
            "WHERE a.discord = ? ORDER BY a.key IS u.active DESC, a.taken DESC LIMIT 1", (discord,)
        ).fetchone()
        return row["key"] if row else None

    def account(self, discord: str, rsn: str | None) -> tuple[str, str]:
        """Key and name of an account of this player. No name: the active account."""
        key = self._own(discord, rsn) if rsn else self.active(discord)
        if not key:
            raise Refused(404, "No account is linked. Type /register.")
        return key, self.db.execute("SELECT rsn FROM accounts WHERE key = ?", (key,)).fetchone()["rsn"]

    def data(self, key: str) -> tuple[int, dict[str, Any]]:
        row = self.db.execute("SELECT taken, data FROM accounts WHERE key = ?", (key,)).fetchone()
        return row["taken"], json.loads(gzip.decompress(row["data"]))

    def hiscores(self, key: str) -> tuple[int, dict[str, Any] | None] | None:
        """Time and data of the last answer. Data None: the player was not on the hiscores."""
        row = self.db.execute("SELECT asked, data FROM hiscores WHERE key = ?", (key,)).fetchone()
        return (row["asked"], json.loads(row["data"]) if row["data"] else None) if row else None

    def save_hiscores(self, key: str, data: dict[str, Any] | None) -> None:
        # The player can unlink the account while the hiscores answer. Then store nothing.
        self.db.execute(
            "INSERT OR REPLACE INTO hiscores SELECT key, ?, ? FROM accounts WHERE key = ?",
            (self.now(), json.dumps(data) if data else None, key),
        )

    def _own(self, discord: str, rsn: str) -> str:
        row = self.db.execute("SELECT key FROM accounts WHERE key = ? AND discord = ?", (key_of(rsn), discord)).fetchone()
        if not row:
            raise Refused(404, "You have no linked account with that name.")
        return row["key"]

    def use(self, discord: str, rsn: str | None) -> None:
        """No name: use the account with the newest data."""
        key = self._own(discord, rsn) if rsn else None
        self.db.execute("INSERT OR REPLACE INTO users VALUES (?, ?)", (discord, key))

    def unlink(self, discord: str, rsn: str) -> None:
        """Deletes all data of the account. After the last account, the PCs of this player are not linked any more."""
        key = self._own(discord, rsn)
        with self._change():
            self.db.execute("DELETE FROM accounts WHERE key = ?", (key,))
            self.db.execute("DELETE FROM days WHERE key = ?", (key,))
            self.db.execute("DELETE FROM hiscores WHERE key = ?", (key,))
            self.db.execute("UPDATE users SET active = NULL WHERE discord = ? AND active = ?", (discord, key))
            # Without this, the uploader sends the account again one minute later.
            self.db.execute("INSERT OR IGNORE INTO removed VALUES (?, ?)", (discord, key))
            if not self.db.execute("SELECT 1 FROM accounts WHERE discord = ?", (discord,)).fetchone():
                for table in ("devices", "users", "codes", "removed"):
                    self.db.execute(f"DELETE FROM {table} WHERE discord = ?", (discord,))
