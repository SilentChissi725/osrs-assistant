"""Builds Wiki/search.db from Wiki/pages.db. The search only reads search.db, and it changes in one step."""

from __future__ import annotations

import json
import re
import sqlite3
import time
import zlib
from collections import Counter, defaultdict
from pathlib import Path

from .clean import _args, sections
from .gear import gear
from .monster import monster
from .money import _fields, method
from .quests import is_quest, label, quest

FORMAT = 9  # Change this number if the content of search.db changes. Then the next start builds it again.
MAX_PART = 1600  # characters

TABLES = """
CREATE TABLE facts (name TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID;
CREATE TABLE pages (id INTEGER PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL, links INTEGER NOT NULL);
CREATE TABLE parts (id INTEGER PRIMARY KEY, page INTEGER NOT NULL, heading TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE names (name TEXT NOT NULL, page INTEGER NOT NULL, heading TEXT, own INTEGER NOT NULL);
CREATE TABLE gear (page INTEGER PRIMARY KEY, slot TEXT NOT NULL, needs TEXT NOT NULL, bonuses TEXT NOT NULL, effect TEXT NOT NULL);
CREATE TABLE monsters (page INTEGER PRIMARY KEY, stats TEXT NOT NULL);
CREATE TABLE quests (page INTEGER PRIMARY KEY, name TEXT NOT NULL, quest TEXT NOT NULL);
CREATE TABLE money (page INTEGER PRIMARY KEY, method TEXT NOT NULL);
CREATE TABLE spelling (word TEXT PRIMARY KEY, weight REAL NOT NULL) WITHOUT ROWID;
CREATE VIRTUAL TABLE words USING fts5 (title, heading, text, content='', tokenize="porter unicode61 remove_diacritics 2");
"""
OLD = re.compile(
    r"\((historical|beta|deadman|last man standing|leagues?|.*league|removed|discontinued|unobtainable item)\)|league\b|leagues\b|/transcript|"
    r"^transcript|historical|deadman|\bbeta\b|april fools|\bpoll\b|/changes|/gallery|speedrun|cancelled|^welcome screen|tournament world", re.I)


def key(name: str) -> str:
    """The form in which names are compared: "Kree'arra" = "kree arra" = "kreearra" needs two keys, see names()."""
    return " ".join(re.sub(r"[^\w+]+", " ", re.sub(r"['’`]", "", name.lower())).split())


def kind_of(title: str, code: str) -> str:
    low = code[:6000].lower()
    if "{{disambig" in low or "{{disambig" in code[-600:].lower():
        return "list"  # only a list of pages with the same name
    if OLD.search(title) or "{{gone" in low or "{{discontinued" in low or "{{no longer obtainable" in low:
        return "old"
    if title.endswith("/Strategies"):
        return "strategy"
    if title.endswith("/Quick guide"):
        return "quick guide"
    if title.startswith("Money making guide"):
        return "money"
    if title.endswith(" training"):
        return "training"
    if "/level up table" in title.lower() or "/experience table" in title.lower():
        return "table"
    for box in ("quest", "monster", "item", "npc", "shop", "location", "scenery"):
        if "{{infobox " + box in low:
            return box
    return "other"


def split(text: str) -> list[str]:
    """Divides a long text between lines, and never in the middle of a row of a table."""
    parts, now = [], ""
    for line in text.split("\n"):
        while len(line) > MAX_PART:
            cut = max(line.rfind(". ", 0, MAX_PART), line.rfind("; ", 0, MAX_PART), line.rfind(" ", 0, MAX_PART), 200) + 1
            parts += [now] if now else []
            now, line = line[:cut].strip(), line[cut:].strip()
        if now and len(now) + len(line) > MAX_PART:
            parts.append(now)
            now = line
        else:
            now = f"{now}\n{line}" if now else line
    return parts + [now] if now else parts


# A line can have a footnote, and the footnote is a template in the line.
_INSIDE = r"(?:[^{}]|\{\{(?:[^{}]|\{\{[^{}]*\}\})*\}\})*"
SOURCE_LINE = re.compile(r"\{\{\s*(DropsLine|DropsLineReward|DropsLineClue|DropsLineSkill|StoreLine)\s*\|(" + _INSIDE + r")\}\}", re.I)
SOURCE_WORDS = {"dropsline": "dropped by", "dropslinereward": "reward from", "dropslineclue": "reward from", "dropslineskill": "gathered or stolen from", "storeline": "sold by"}


def sources(codes: dict[str, str], other: dict[str, str] | None = None) -> dict[str, list[str]]:
    """Where an item comes from. The wiki shows this on the page of the item, but the code has it only on the other pages.

    `other`: different names of a page in small letters. "Sanguinesti staff (uncharged)" is on the page of the staff.
    """
    found: dict[str, list[str]] = defaultdict(list)
    for title, code in codes.items():
        if OLD.search(title):
            continue
        for match in SOURCE_LINE.finditer(code):
            named = {name: re.sub(r"\{\{.*", "", value, flags=re.S).strip() for name, value in _fields("x|" + match.group(2)).items()}
            item = re.sub(r"[\[\]]", "", named.get("name", "")).split("#")[0]
            if not item:
                continue
            kind = match.group(1).lower()
            if kind == "storeline":
                line = f"sold by {title}"
            else:
                facts = [f for f in (named.get("quantity") and f"quantity {named['quantity']}", named.get("rarity") and not named["rarity"].endswith("/") and f"chance {named['rarity']}") if f]
                line = f"{SOURCE_WORDS[kind]} {title}" + (f" ({', '.join(facts)})" if facts else "")
            item = item.strip().lower()
            for name in {item, (other or {}).get(item, item)}:
                if line not in found[name]:
                    found[name].append(line)
    return found


def build(source: Path, target: Path) -> dict[str, float]:
    start = time.time()
    old = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    rows = old.execute("SELECT id, title, text FROM pages").fetchall()
    codes = {title: zlib.decompress(text).decode() for _, title, text in rows}
    redirects = old.execute("SELECT name, title, heading FROM redirects").fetchall()
    old.close()
    origin = sources(codes, {name.lower(): title.lower() for name, title, heading in redirects})
    links: dict[str, int] = defaultdict(int)
    for code in codes.values():
        for name in set(re.findall(r"\[\[([^\[\]|#:]+)", code)):
            links[name[:1].upper() + name[1:]] += 1

    temporary = target.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    db = sqlite3.connect(temporary, isolation_level=None)
    db.executescript("PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF;" + TABLES + "BEGIN;")
    ids = {title: id for id, title, _ in rows}
    quests = {title: label(title) for title, code in codes.items() if is_quest(title, code)}
    labels = set(quests.values())
    things = {title.lower(): title for title, code in codes.items() if re.search(r"\{\{Infobox (?:Item|Bonuses)\b", code, re.I)}
    things.update({name.lower(): title for name, title, _ in redirects if title.lower() in things and name.lower() not in things})
    number = 0
    for id, title, _ in rows:
        code = codes[title]
        db.execute("INSERT INTO pages VALUES (?, ?, ?, ?)", (id, title, kind_of(title, code), links[title]))
        parts = [(part.heading, text) for part in sections(code, codes.get) for text in split(part.text)]
        if wearable := gear(code):
            facts = json.loads(wearable[2])
            facts["quests"] = [name for name in dict.fromkeys(label(n) for n in facts["quests"]) if name in labels]
            wearable = (*wearable[:2], json.dumps(facts), wearable[3])
            db.execute("INSERT INTO gear VALUES (?, ?, ?, ?, ?)", (id, *wearable))
        if stats := monster(code):
            db.execute("INSERT INTO monsters VALUES (?, ?)", (id, stats))
        if title.startswith("Money making guide/") and (way := method(code)):
            db.execute("INSERT INTO money VALUES (?, ?)", (id, way))
        if title in quests and (needs := quest(code, labels, things)):
            db.execute("INSERT INTO quests VALUES (?, ?, ?)", (id, quests[title], needs))
        where = origin.get(title.lower(), [])
        if where:
            # The best sources first: a page with many links is about a well known monster or shop.
            where = sorted(where, key=lambda line: -links[re.sub(r"^(dropped by|reward from|sold by) | \(.*", "", line)])[:60]
            parts += [("Item sources", text) for text in split(f"Where to get {title}:\n" + "\n".join(f"- {line}" for line in where))]
        for heading, text in parts:
            number += 1
            db.execute("INSERT INTO parts VALUES (?, ?, ?, ?)", (number, id, heading, text))
            db.execute("INSERT INTO words (rowid, title, heading, text) VALUES (?, ?, ?, ?)", (number, title.replace("/", " "), heading, text))
    # Words that the wiki uses. Weight above 0: a word in the title of a page, so it can be the correction of a typing error.
    counts: Counter[str] = Counter()
    for (text,) in db.execute("SELECT text FROM parts"):
        counts.update(re.findall(r"[a-z]{3,}", text.lower().replace("'", "")))
    spelling = {word: 0.0 for word, count in counts.items() if count >= 5}
    for title in ids:
        if not OLD.search(title):
            for word in set(re.findall(r"[a-z]{3,}", key(title))):
                spelling[word] = max(spelling.get(word, 0.0), 1 + links[title])
    db.executemany("INSERT INTO spelling VALUES (?, ?)", spelling.items())
    names = {(key(title), id, None, 1) for title, id in ids.items()}
    names |= {(key(name), ids[title], heading, 0) for name, title, heading in redirects if title in ids}
    # "kreearra" for "kree arra": players and speech to text put spaces in different places.
    names |= {(name.replace(" ", ""), id, heading, 0) for name, id, heading, _ in list(names) if " " in name and len(name) > 6}
    db.executemany("INSERT INTO names VALUES (?, ?, ?, ?)", [n for n in names if n[0]])
    db.execute("CREATE INDEX names_name ON names (name)")
    db.execute("CREATE INDEX parts_page ON parts (page)")
    db.execute("INSERT INTO words (words) VALUES ('optimize')")
    facts = {"format": FORMAT, "built": int(time.time()), "pages": len(rows), "parts": number, "seconds": round(time.time() - start, 1)}
    db.executemany("INSERT INTO facts VALUES (?, ?)", [(name, str(value)) for name, value in facts.items()])
    db.execute("COMMIT")
    db.close()
    temporary.replace(target)
    return facts
