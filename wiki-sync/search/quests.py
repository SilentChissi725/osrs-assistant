"""The requirements of a quest as data: levels, earlier quests, items and monsters."""

from __future__ import annotations

import json
import re

from .clean import _find
from .money import _fields


def is_quest(title: str, code: str) -> bool:
    chapter = title.startswith("Recipe for Disaster/") and title.count("/") == 1
    return bool(re.search(r"\{\{Infobox (?:Mini)?quest\b", code, re.I)) and ("/" not in title or chapter)


def label(title: str) -> str:
    """The name that the game uses. The wiki has pages such as "Recipe for Disaster/Freeing Evil Dave"."""
    title = title.replace("_", " ").split("#")[0].strip()
    if title.startswith("Recipe for Disaster/"):
        chapter = re.sub(r"^(?:Freeing|Defeating) (?:the )?", "", title.split("/")[1])
        return "Recipe for Disaster - " + {"Goblin generals": "Wartface & Bentnoze"}.get(chapter, chapter)
    return re.sub(r" \((?:mini)?quest\)$", "", title)


def _links(text: str) -> list[str]:
    return [name.split("#")[0].replace("_", " ").strip() for name in re.findall(r"\[\[([^\[\]|]+)", text)]


def _text(line: str) -> str:
    line = re.sub(r"<!--.*?-->|<ref[^>]*/>|<ref.*?</ref>", "", line, flags=re.S)
    line = re.sub(r"\{\{SCP\|\s*([^|{}]+)\|\s*(\d[^|{}]*)[^{}]*\}\}", r"\2 \1", line, flags=re.I)
    line = re.sub(r"\{\{SCP\|\s*([^|{}]+)[^{}]*\}\}", r"\1", line, flags=re.I)
    line = re.sub(r"\{\{plink[pt]?\|([^|{}]+)[^{}]*\}\}", r"\1", line, flags=re.I)
    line = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]]*)\]\]", r"\1", line)
    line = " ".join(re.sub(r"\{\{[^{}]*\}\}|'{2,}|<[^>]+>|^[*# ]+", " ", line).split())
    return re.sub(r"\b(\d+ )(\w+) \2\b", r"\1\2", line)  # "13 Magic Magic"


def _lines(text: str) -> list[str]:
    return [line for line in text.split("\n") if line.strip(" *")]


def quest(code: str, labels: set[str]) -> str | None:
    """`labels`: the names of all quests. Other links in the requirements are places or items."""
    box = _find(code, "Quest details") or _find(code, "quest details")
    if not box:
        return None
    named = _fields(box[2:-2])
    levels: dict[str, list[object]] = {}
    quests: list[str] = []
    other: list[str] = []
    for line in _lines(named.get("requirements", "")):
        depth = re.match(r"[* ]*", line).group().count("*")
        skills = re.findall(r"\{\{SCP\|\s*(\w+)\s*\|\s*(\d+)", line, re.I)
        earlier = [label(name) for name in re.findall(r"\[\[([^\[\]|]+)", line) if label(name) in labels]
        words = re.sub(r"\s*\(.*", "", _text(line))  # "15 Agility (47 is recommended)"
        boost = re.search(r"\{\{Boostable\|\s*(\w+)", line, re.I)
        # "10 Slayer or the gas mask" is not a fixed level.
        fixed = not re.search(r"\bor\b|recommend|optional|\bif\b|partial|started", words, re.I)
        if skills and fixed and "sum of" not in words:
            for skill, level in skills:
                if int(level) > int(levels.get(skill.capitalize(), [0])[0]):
                    levels[skill.capitalize()] = [int(level), bool(boost and boost.group(1).lower() in ("yes", "y")), bool(re.search(r"\{\{Questreqstart\|\s*yes", line, re.I))]
        elif earlier and fixed and (len(words) <= len(earlier[0]) + 3 or earlier[0].startswith("Recipe for Disaster - ")):
            # Each earlier quest has its own entry, thus the deeper lines of the tree are not necessary.
            if depth <= 2:
                quests.append(earlier[0])
        elif words and not _text(line).endswith(":") and not re.fullmatch(r"(?i).*:|.*the following(?: quests?)?|none|no requirements\.?|all prerequisite quest requirements", words):
            if earlier and re.match(r"(?i)complet(?:ion of|ed) ", words) and fixed:
                quests.extend(earlier)
            elif depth <= 2 or not earlier:  # A deeper quest is a requirement of a different quest.
                other.append(_text(line))
    items = [[_text(line), [n for n in _links(line)][:6]] for line in _lines(named.get("items", "")) if not re.fullmatch(r"(?i)none\.?", _text(line))]
    return json.dumps({
        "start": _text(named.get("start", "")), "difficulty": _text(named.get("difficulty", "")), "length": _text(named.get("length", "")),
        "levels": levels, "quests": list(dict.fromkeys(quests)), "other": other[:12], "items": items[:45],
        "recommended": [_text(line) for line in _lines(named.get("recommended", ""))][:12],
        "kills": [_text(line) for line in _lines(named.get("kills", "")) if "none" not in line.lower()[:8]][:20],
    }, ensure_ascii=False)
