"""Finds the parts of the wiki copy that answer a question.

1. Find names of pages in the question. The wiki has 220,000 other names, with nicknames and typing errors.
2. Find what the player wants: a fight, a quest, money, training. Then the guide is better than the page itself.
3. Search the words in all pages, and put the results of the three steps together.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from pathlib import Path
from typing import Any, NamedTuple

from .index import FORMAT, key


class Hit(NamedTuple):
    title: str
    heading: str
    text: str
    score: float
    kind: str

    @property
    def link(self) -> str:
        return "https://oldschool.runescape.wiki/w/" + self.title.replace(" ", "_").replace("?", "%3F")


# Short words of players, and the word that the wiki uses.
SAME = {"hp": "hitpoints", "spec": "special", "gear": "equipment", "setup": "equipment", "req": "requirements", "reqs": "requirements", "kc": "kill",
        "def": "defence", "str": "strength", "att": "attack", "atk": "attack", "mage": "magic", "pray": "prayer", "tele": "teleport", "lvl": "level",
        "weak": "weakness", "beat": "strategy", "craft": "creation", "wear": "requires", "wield": "requires", "level": "requires"}
# What the player wants, and the headings that have it.
HEADINGS = {
    "gear": (r"gear|set ?ups?|equipment|weapons?|armou?r|wear|bring", r"equipment|setup|gear|inventory"),
    "steps": (r"first step|steps?|walkthrough|start", r"walkthrough|start|details"),
    "needs": (r"requirements?|reqs?|need|required|items", r"details|requirement|start"),
    "special": (r"spec(?:ial)?(?: attack)?", r"special attack"),
    "stats": (r"stats?|bonus|stab|slash|crush", r"combat stats|bonuses"),
    "make": (r"make|create|craft|brew|build", r"creation|making|recipe"),
    "source": (r"where|drops?|dropped|get|buy|sells?|obtain|drop rate", r"item sources|obtaining|location|getting|acquisition"),
    "fight": (r"kill|fight|beat|defeat|survive|deal with|strategy|ghosts|attack", r"strategy|fight|overview|mechanic|attack|phase"),
    "place": (r"where is|where are|get to|go to|location", r"location|getting there|transport|travel|access"),
}


def distance(a: str, b: str, most: int) -> int:
    """Number of typing errors between two words: a wrong, missing, extra or exchanged letter. Stops above `most`."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    before: list[int] = []
    last = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        now = [i]
        for j, y in enumerate(b, 1):
            cost = min(last[j] + 1, now[j - 1] + 1, last[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, before[j - 2] + 1)
            now.append(cost)
        if min(now) > most:
            return most + 1
        before, last = last, now
    return last[-1]


def stem(word: str) -> str:
    return re.sub(r"(?<=\w{3})(ies|ing|ed|es|s)$", "", SAME.get(word, word))


# Words that say nothing about the subject.
EMPTY = set(
    "a an the is are was be been am do does did how what where when which who whom why can could should would will shall may might must i me my "
    "you your we it its he she they them this that these those to of in on at for from with without by and or but if then than as so not no yes "
    "get got give gives need needs want have has had use used using bring go going make made there here about into out up down off over any some "
    "much many more most best better good bad great please tell show find way ways thing things work works 2 u ur osrs runescape game player "
    "worth right now currently still just also too very really s t re ve ll d m after before start first step between vs versus "
    "whats wheres hows whos whens whys im ive id ill youre dont doesnt didnt isnt arent cant wont wouldnt couldnt shouldnt lets thats theres "
    "wat wut wich witch wanna gonna gotta idk pls plz thx hey hi ok okay yo bro lol tbh atm rn etc like know think help someone anyone people "
    "non without except instead maybe actually even ever always never again well new old use uses used using able been being going".split()
)
# These are names of pages too, but in a question they are normal words.
COMMON = set(
    "gear setup weapon armour armor stats stat level levels money profit kill kills killing fight boss bosses drop drops rate rates item items "
    "requirements requirement quest quests train training guide strategy strategies xp experience hp hitpoints attack defence strength magic ranged "
    "melee prayer spec special bonus head reward rewards task tasks hard easy medium elite cheap fast fastest slow quick hour per each cost price buy sell "
    "shop teleport cape cloak set weak weakness points point unlock change steps step mid low high early late account method methods activity stab slash crush "
    "food inventory ghosts ice attacks runes rune iron steel gold cave dungeon cook fish mine run walk talk talking survive deal deals switch kc hits hit max "
    "main skill skills combat players monster monsters npc area map location place near closest repair cure catch beat code works stack protect ironman".split()
)
WANT = {
    "strategy": r"gear|set ?ups?|kill|fight|surviv\w*|strateg\w*|beat|defeat|weapons? for|for (?:the )?\w+$|inventor\w+|equipment|tactics?|solo|attack pattern|mechanics?|ghosts|switch|bring|safe ?spot|do the|guide|deal with|best .* (?:at|for|against)",
    "quick guide": r"quest|steps?|walkthrough|items? (?:do i |i )?need|required items|talking to|quick guide|guide|start|requirements|bring|bosses in|puzzle|gear",
    "money": r"money|gp|profit|gold per|per hour|money ?mak\w+|rich",
    "training": r"train\w*|level(?:l?ing)?(?: up)?|fastest|99|xp|exp|experience",
    "source": r"where (?:do|can|to|could)|drops? (?:the|a|from)|what drops|who drops|who sells|buy|how (?:do i|to|can i) (?:get|obtain)|obtain|drop rate|source",
}
SKILLS = {"attack", "strength", "defence", "ranged", "prayer", "magic", "runecraft", "runecrafting", "construction", "hitpoints", "agility",
          "herblore", "thieving", "crafting", "fletching", "slayer", "hunter", "mining", "smithing", "fishing", "cooking", "firemaking",
          "woodcutting", "farming", "sailing", "melee"}
NOT = re.compile(r"\b(?:non|no|not|without|except|dont want|don't want|instead of)[ -]+(?:using |use |a |an |any |the )*([a-z']+)")
KIND = {"old": 0.25, "list": 0.1, "table": 0.6, "scenery": 0.6, "npc": 0.85}


# Short forms for which the wiki has a page with more than one meaning. Checked with the wiki copy.
NICKNAMES = {"whip": "Abyssal whip", "bp": "Toxic blowpipe", "blowpipe": "Toxic blowpipe", "claws": "Dragon claws", "tassets": "Bandos tassets", "void": "Void Knight equipment",
             "jad": "TzTok-Jad", "tent": "Abyssal tentacle", "tentacle": "Abyssal tentacle", "salve": "Salve amulet", "ppots": "Prayer potion", "prayer pots": "Prayer potion", "ppot": "Prayer potion", "cg": "The Gauntlet (Corrupted)",
             "fang": "Osmumten's fang", "zuk": "TzKal-Zuk", "kq": "Kalphite Queen", "kbd": "King Black Dragon", "dks": "Dagannoth Kings", "anguish": "Necklace of anguish",
             "fury": "Amulet of fury", "torture": "Amulet of torture", "sire": "Abyssal Sire", "hydra": "Alchemical Hydra"}

# These have a page with a different meaning.
NO_NAMES = {"lvl", "lvls", "quiz", "osrs", "rl", "xp", "hp", "gp", "gold", "def", "str", "atk", "irl", "afk", "lol", "pls", "plz", "ty", "thx", "viele", "hat", "der", "die", "das", "und", "wie"}


class Search:
    """Reads search.db. The wiki program replaces that file as a whole, thus use fresh() before each question."""

    def __init__(self, path: Path) -> None:
        self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        self.pages = {id: (title, kind, links) for id, title, kind, links in self.db.execute("SELECT * FROM pages")}
        self.ids = {title: id for id, (title, _, _) in self.pages.items()}
        self.known: set[str] = set()
        self.right: dict[int, list[tuple[str, float]]] = {}  # words of titles, by their length
        for word, weight in self.db.execute("SELECT word, weight FROM spelling"):
            self.known.add(word)
            if weight and len(word) >= 4:
                self.right.setdefault(len(word), []).append((word, weight))

    def correct(self, question: str) -> str:
        """Corrects typing errors in words that the wiki does not have: "vorkatn" becomes "vorkath"."""
        words = key(question).split()
        for place, word in enumerate(words):
            if len(word) < 4 or word in self.known or word in EMPTY or word in COMMON or word in SAME or not word.isalpha():
                continue
            if self.db.execute("SELECT 1 FROM names WHERE name IN (?, ?) LIMIT 1", (word, word.rstrip("s"))).fetchone():
                continue
            most = 1 if len(word) < 6 else 2
            best: tuple[float, str] | None = None
            for size in range(len(word) - most, len(word) + most + 1):
                for right, weight in self.right.get(size, ()):
                    steps = distance(word, right, most)
                    if steps <= most:
                        # Few errors first, then the same first letter, then the page that the wiki uses most.
                        value = -steps * 10 + 4 * (right[0] == word[0]) + math.log1p(weight)
                        if best is None or value > best[0]:
                            best = (value, right)
            if best:
                words[place] = best[1]
        return " ".join(words)

    def meant(self, question: str) -> dict[str, str]:
        """Nicknames and typing errors in a question, with the correct name: {"tbow": "Twisted bow"}.

        Only if it is clear. A wrong name is worse than no name, because the model believes it.
        """
        found: dict[str, str] = {}
        text = f" {key(question)} "
        for short, name in NICKNAMES.items():
            if f" {short} " in text:
                found[short] = name
                text = text.replace(f" {short} ", " | ")
        for word in text.split():
            if not word.isalnum() or word.isdigit() or len(word) < 2 or word in EMPTY or word in COMMON or word in NO_NAMES or self._usual(word):
                continue
            page = self.page_of(word) if len(word) <= 7 else None
            if not page and len(word) >= 6 and (right := self.correct(word)) != word and distance(word, right, 1) <= 1:
                page = self.page_of(right)
            if page and key(title := self.pages[page][0]) not in (word, word.rstrip("s")):
                found[word] = title
        return found

    def _usual(self, word: str) -> bool:
        """A word that is in many texts of the wiki is a normal word and not a nickname."""
        return self.db.execute("SELECT count(*) FROM (SELECT 1 FROM words WHERE words MATCH ? LIMIT 60)", (f'"{word}"',)).fetchone()[0] >= 60

    def names(self, question: str, normal_words: bool = False) -> dict[int, float]:
        """Pages that the question names, with a weight. Longer names win: "dragon claws" is not "dragon".

        `normal_words`: also use a word such as "runes" as a name. Only if the question has no better name.
        """
        words = key(question).split()
        found: list[tuple[int, int, float, int]] = []
        for start in range(len(words)):
            for end in range(min(len(words), start + 7), start, -1):
                group = words[start:end]
                if all(w in EMPTY for w in group) or (len(group) == 1 and ((group[0] in COMMON and not normal_words) or len(group[0]) < 3)):
                    continue
                if group[0] in EMPTY - {"the"} or group[-1] in EMPTY:
                    continue
                text = " ".join(group)
                rows = self.db.execute("SELECT page, max(own) FROM names WHERE name IN (?, ?) GROUP BY page", (text, text.rstrip("s") if len(text) > 4 else text)).fetchall()
                for page, own in rows:
                    weight = sum(0.3 if (w in COMMON or w in EMPTY) and not normal_words else 1 for w in group)
                    if len(group) > 1:
                        weight = max(weight, 1.2)  # two normal words together can be a name: "buy runes"
                    found.append((start, end, weight * (1.15 if own else 1), page))
        result: dict[int, float] = {}
        taken: set[int] = set()
        for start, end, weight, page in sorted(found, key=lambda f: (-(f[1] - f[0]), -f[2])):
            if taken & set(range(start, end)) and page not in result:
                if any(set(range(start, end)) <= set(range(s, e)) and (s, e) != (start, end) for s, e, _, _ in found):
                    continue
            taken |= set(range(start, end))
            title, kind, _ = self.pages[page]
            result[page] = max(result.get(page, 0), weight * KIND.get(kind, 1))
        return result

    def _related(self, page: int, want: set[str]) -> dict[str, float]:
        """The guide pages of a subject, if the player wants a guide."""
        title = self.pages[page][0]
        base = title.split("/")[0]
        result: dict[str, float] = {}
        if "strategy" in want:
            result[f"{base}/Strategies"] = 1.5
        if "quick guide" in want:
            result[f"{base}/Quick guide"] = 1.4
        if "training" in want:
            for prefix in ("Pay-to-play ", ""):
                result[f"{prefix}{base} training"] = 1.5
        return {name: weight for name, weight in result.items() if name in self.ids}

    def find(self, question: str, limit: int = 5, for_each_page: int = 3) -> list[Hit]:
        question = question[:300]
        # "non-melee": do not search for melee. The language model gets the full question.
        unwanted = {w for w in NOT.findall(question.lower().replace("\u2019", "'")) if w in SKILLS or w in COMMON}
        question = self.correct(question)
        if unwanted:
            question = " ".join(w for w in question.split() if w not in unwanted)
        low = " " + question
        want = {name for name, words in WANT.items() if re.search(rf"\b(?:{words})\b", low)}
        named = self.names(question) or self.names(question, normal_words=True)
        boost: dict[int, float] = {}
        for page, weight in named.items():
            boost[page] = max(boost.get(page, 0), weight)
            for title, factor in self._related(page, want).items():
                boost[self.ids[title]] = max(boost.get(self.ids[title], 0), weight * factor)
        words = [w for w in key(question).split() if w not in EMPTY]
        for skill in SKILLS & set(words):
            if "training" in want:
                name = "Runecraft" if skill == "runecrafting" else skill.capitalize()
                for prefix in ("Pay-to-play ", ""):
                    if f"{prefix}{name} training" in self.ids:
                        boost[self.ids[f"{prefix}{name} training"]] = 2.0
        if "money" in want:
            guides = [id for id, (_, kind, _) in self.pages.items() if kind == "money"]
            subjects = [self.pages[page][0].lower().split("/")[0] for page in named]
            for id in guides:
                title = self.pages[id][0].lower()
                if any(s in title for s in subjects):
                    boost[id] = max(boost.get(id, 0), 3.0)
            if "Money making guide" in self.ids:
                main = self.ids["Money making guide"]
                boost[main] = max(boost.get(main, 0), 1.0 if subjects else 2.0)

        scores: dict[int, float] = {}
        if words:
            query = " OR ".join('"' + w.replace('"', "") + '"' for w in dict.fromkeys(words))
            rows = self.db.execute(
                "SELECT w.rowid, p.page, bm25(words, 6.0, 3.0, 1.0) FROM words w JOIN parts p ON p.id = w.rowid "
                "WHERE words MATCH ? ORDER BY 3 LIMIT 400", (query,)).fetchall()
            for part, _, rank in rows:
                scores[part] = -rank
        for page in boost:
            missing = self.db.execute("SELECT id FROM parts WHERE page = ?", (page,)).fetchall()
            for (part,) in missing:
                scores.setdefault(part, 0.0)
        top = max(scores.values(), default=0) or 1.0

        by_page: dict[int, list[tuple[float, int]]] = {}
        details = self._details(list(scores))
        for part, value in scores.items():
            page, heading, _ = details[part]
            title, kind, links = self.pages[page]
            score = value / top
            if "source" in want and heading == "Item sources" and page in named:
                score += 0.6
            by_page.setdefault(page, []).append((score, part))
        ranked = []
        for page, parts in by_page.items():
            parts.sort(reverse=True)
            _, kind, links = self.pages[page]
            score = (parts[0][0] + boost.get(page, 0)) * KIND.get(kind, 1) * (1 + 0.02 * math.log1p(links))
            ranked.append((score, page, parts))
        ranked.sort(key=lambda r: r[0], reverse=True)
        hits = []
        for score, page, parts in ranked[:limit]:
            title, kind, _ = self.pages[page]
            room = max(1, for_each_page - (score < ranked[0][0] / 2))
            hits += [Hit(title, heading, text, round(score, 2), kind) for heading, text in self._best_parts(page, question, low)[:room]]
        return hits

    def _best_parts(self, page: int, question: str, low: str) -> list[tuple[str, str]]:
        """The parts of a page that say most about the question. The name of the page does not count: it is in all parts."""
        parts = self.db.execute("SELECT heading, text FROM parts WHERE page = ? ORDER BY id", (page,)).fetchall()
        title = {stem(w) for w in key(self.pages[page][0]).split()}
        asked = {stem(w) for w in key(question).split() if w not in EMPTY} - title
        bags = [(set(map(stem, key(heading).split())), [stem(w) for w in key(text).split()]) for heading, text in parts]
        wanted = [headings for words, headings in HEADINGS.values() if re.search(rf"\b(?:{words})\b", low)]
        result = []
        for number, ((heading, text), (head, body)) in enumerate(zip(parts, bags)):
            value = 0.7 if number == 0 else 0.0
            for word in asked:
                have = sum(word in h or word in b for h, b in bags)
                if have and (word in head or word in body):
                    value += math.log(1 + len(parts) / have) * (1.5 * (word in head) + min(body.count(word), 3) / 3 + 0.4)
            value += sum(1.6 for headings in wanted if re.search(headings, heading, re.I))
            if "Recommended equipment" in text and any("equipment" in h for h in wanted):
                value += 3
            value *= min(1, 0.4 + len(text) / 300)  # a very short part says little
            result.append((value - number * 0.002, heading, text))
        result.sort(key=lambda p: -p[0])
        return [(heading, text) for _, heading, text in result]

    def _details(self, parts: list[int]) -> dict[int, tuple[int, str, str]]:
        result: dict[int, tuple[int, str, str]] = {}
        for start in range(0, len(parts), 500):
            group = parts[start:start + 500]
            marks = ",".join("?" * len(group))
            for id, page, heading, text in self.db.execute(f"SELECT id, page, heading, text FROM parts WHERE id IN ({marks})", group):
                result[id] = (page, heading, text)
        return result

    def page_of(self, name: str) -> int | None:
        """The page with this name or other name. Items of a player can have a number at the end: "Dharok's helm 75"."""
        for text in (name, re.sub(r"\s+\d+$", "", name), re.sub(r"\s*\([^)]*\)$", "", name)):
            row = self.db.execute("SELECT page FROM names WHERE name = ? ORDER BY own DESC LIMIT 1", (key(text),)).fetchone()
            if row:
                return row[0]
        return None

    def gear(self, name: str) -> dict[str, Any] | None:
        page = self.page_of(name)
        row = self.db.execute("SELECT slot, needs, bonuses, effect FROM gear WHERE page = ?", (page,)).fetchone() if page else None
        return {"slot": row[0], "needs": json.loads(row[1]), **json.loads(row[2]), "effect": row[3]} if row else None

    def all_gear(self) -> dict[str, dict[str, Any]]:
        rows = self.db.execute("SELECT page, slot, needs, bonuses, effect FROM gear").fetchall()
        return {self.pages[page][0]: {"slot": slot, "needs": json.loads(needs), **json.loads(bonuses), "effect": effect} for page, slot, needs, bonuses, effect in rows}

    def monster(self, name: str) -> dict[str, Any] | None:
        """The defence of a monster, for the damage of a weapon against it."""
        page = self.page_of(name) or self.page_of(self.correct(name))
        row = self.db.execute("SELECT stats FROM monsters WHERE page = ?", (page,)).fetchone() if page else None
        return {"name": self.pages[page][0], **json.loads(row[0])} if row else None

    def quests(self) -> dict[str, dict[str, Any]]:
        """All quests with their requirements, see quests.py."""
        return {name: {"page": self.pages[page][0], **json.loads(quest)} for page, name, quest in self.db.execute("SELECT page, name, quest FROM quests")}

    def methods(self) -> list[dict[str, Any]]:
        """The money making guides as numbers, see money.py."""
        rows = self.db.execute("SELECT page, method FROM money ORDER BY page").fetchall()
        return [{"title": self.pages[page][0], **json.loads(method)} for page, method in rows]

    def read(self, name: str, about: str = "", limit: int = 6000) -> dict[str, Any] | None:
        """One page. With `about`, the parts that fit it best, in the order of the page."""
        page = self.page_of(name) or self.page_of(self.correct(name))
        if page is None:
            return None
        rows = self.db.execute("SELECT id, heading, text FROM parts WHERE page = ? ORDER BY id", (page,)).fetchall()
        place = {(heading, text): n for n, (_, heading, text) in enumerate(rows)}
        about = " ".join(about.lower().split())
        order = self._best_parts(page, about, " " + about) if about else [(h, t) for _, h, t in rows]
        chosen: list[tuple[str, str]] = []
        size = 0
        for heading, text in order:
            if size + len(text) > limit and chosen:
                break
            chosen.append((heading, text))
            size += len(text)
        chosen.sort(key=lambda part: place[part])
        title = self.pages[page][0]
        return {"title": title, "parts": chosen, "headings": list(dict.fromkeys(h for _, h, _ in rows if h)), "link": Hit(title, "", "", 0, "").link}

    def close(self) -> None:
        self.db.close()

    def facts(self) -> dict[str, Any]:
        return dict(self.db.execute("SELECT name, value FROM facts"))


class Box:
    """Gives the search, and opens it again after the wiki program made a new file. None: there is no file for this version yet."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.search: Search | None = None
        self.file: tuple[int, int] | None = None

    def fresh(self) -> Search | None:
        try:
            state = self.path.stat()
        except FileNotFoundError:
            return None
        if self.search is None or self.file != (state.st_ino, state.st_mtime_ns):
            with sqlite3.connect(f"file:{self.path}?mode=ro", uri=True) as db:
                made = db.execute("SELECT value FROM facts WHERE name = 'format'").fetchone()
            db.close()
            if not made or made[0] != str(FORMAT):
                return None  # After an update of the bot, the wiki program makes a new file. This takes about a minute.
            old, self.search = self.search, Search(self.path)
            self.file = (state.st_ino, state.st_mtime_ns)
            if old:
                old.close()
        return self.search
