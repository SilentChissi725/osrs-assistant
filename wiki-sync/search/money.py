"""The money making guides as numbers: what a method needs, uses and gives in one hour.

The wiki calculates the profit with program code, so the profit itself is not in the copy.
The assistant calculates it from these numbers and the price log.
"""

from __future__ import annotations

import json
import re

from .clean import _find

SOFT = re.compile(r"recommend|suggest|optional|prefer|ideal|helpful|useful|boost|better|faster|advis|higher|\bor\b|\bfor\b|\bto\b|\bif\b", re.I)
HARD = re.compile(r"requir|need|minimum", re.I)
CALC = re.compile(r"[\d.+\-*/() ]+")


def _solve(code: str) -> str:
    """Calculates {{#expr:…}} and uses the values that the page gives a name: {{#vardefine:x|2}} … {{#var:x}}."""
    code = re.sub(r"<!--.*?-->|<ref[^>]*/>|<ref.*?</ref>|\{\{(?:efn|refn?)\|[^{}]*\}\}", "", code, flags=re.S | re.I)
    names: dict[str, str] = {}

    def step(match: re.Match[str]) -> str:
        kind, _, body = match.group(1).partition(":")
        kind = kind.strip().lower()
        if kind == "#expr":
            value = number(body)
            return match.group(0) if value is None else repr(value)
        if kind == "#vardefine":
            name, _, value = body.partition("|")
            names.setdefault(name.strip(), value.strip())
            return ""
        if kind == "#var" and body.split("|")[0].strip() in names:
            return names[body.split("|")[0].strip()]
        return match.group(0)

    for _ in range(12):
        after = re.sub(r"\{\{(#(?:expr|vardefine|var):[^{}]*)\}\}", step, code, flags=re.I)
        if after == code:
            break
        code = after
    return code


def number(text: str) -> float | None:
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.replace("−", "-")).strip()
    text = re.sub(r"(\([^()]*\)|[\d.]+)\s*\^\s*(\d)(?!\d)", r"\1**\2", text)
    if not text or len(text) > 400 or not CALC.fullmatch(text) or re.search(r"\*\*\s*\D|\*\*\d+\s*\*\*|//", text):
        return None
    try:
        return float(eval(text, {"__builtins__": {}}))  # noqa: S307 - only digits and signs get here
    except (SyntaxError, ZeroDivisionError, OverflowError, TypeError, ValueError):
        return None


def _fields(box: str) -> dict[str, str]:
    """Here a value can have other templates and links in it, and each of them has its own "|"."""
    depth, pieces, last = 0, [], 0
    for sign in re.finditer(r"\{\{|\}\}|\[\[|\]\]|\|", box):
        if sign.group() in ("{{", "[["):
            depth += 1
        elif sign.group() in ("}}", "]]"):
            depth -= 1
        elif depth == 0:
            pieces.append(box[last:sign.start()])
            last = sign.end()
    pieces.append(box[last:])
    pairs = [piece.partition("=") for piece in pieces[1:]]
    return {name.strip().lower(): value.strip() for name, sign, value in pairs if sign}


def _flat(text: str) -> str:
    text = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]]*)\]\]", r"\1", text)
    return " ".join(re.sub(r"'{2,}|\{\{[^{}]*\}\}|<[^>]+>|^\*+", " ", text, flags=re.M).split())


def _levels(text: str, main: bool) -> tuple[dict[str, int], dict[str, int]]:
    """The necessary levels, and the levels that are only a good idea. `main`: the first skill is the work itself, thus necessary."""
    must: dict[str, int] = {}
    good: dict[str, int] = {}
    for line in re.split(r"\n|<br ?/?>", text):
        words = re.sub(r"\{\{[^{}]*\}\}", " ", line)
        into = must if HARD.search(words) or not SOFT.search(words) else good
        for skill, level in re.findall(r"\{\{SCP\|\s*(\w+)\s*\|\s*(\d+)", line, re.I):
            if main:
                must[skill.capitalize()], main = int(level), False
            else:
                into[skill.capitalize()] = max(int(level), into.get(skill.capitalize(), 0))
    return must, {skill: level for skill, level in good.items() if level > must.get(skill, 0)}


def _items(named: dict[str, str], kind: str, kills: float) -> tuple[list[list[object]], list[str]]:
    """[name, number for one hour, fixed price or null], and the names without a clear number."""
    found: list[list[object]] = []
    unclear: list[str] = []
    for key, name in named.items():
        if not re.fullmatch(kind + r"\d+", key) or not name:
            continue
        name = _flat(name) or name.strip("{} ").split("|")[0]
        count = number(named.get(key + "num", "1") or "1")
        value = named.get(key + "value", "")
        price = None
        if value:
            price = number(value)
            guide = re.fullmatch(r"\{\{\s*GEP?\s*\|([^|{}]+)(?:\|([^{}]*))?\}\}", value, re.I)
            if guide and (part := number(guide.group(2) or "1")) is not None and count is not None:
                name, count, price = guide.group(1).strip(), count * part, None
            elif price is None:
                count = None
        if count is None or "{{" in named[key]:
            unclear.append(name)
        else:
            each_hour = named.get(key + "isph", "").lower().startswith("y")
            found.append([name, round(count * (1 if each_hour else kills), 6), price])
    return found, unclear


def method(code: str) -> str | None:
    box = next((b for name in ("Mmgtable", "mmgtable", "#invoke:MmgZahurInputs") if (b := _find(code, name))), "")
    if not box or "recurring" in box[:30].lower():
        return None
    named = _fields(_solve(box)[2:-2])
    kills = number(named.get("kph", "1") or "1")
    if named.get("isperkill", "").lower()[:1] != "y":
        kills = 1.0
    if kills is None or not named.get("activity"):
        return None
    uses, uses_unclear = _items(named, "input", kills)
    gives, gives_unclear = _items(named, "output", kills)
    if "#invoke" in box[:12]:
        # The other supplies of these pages are in program code.
        uses_unclear += [_flat(named[k]) for k in ("herb", "unfinishedpotion") if named.get(k)][-1:]
    if not gives:
        return None
    must, good = _levels(named.get("skill", ""), not named.get("category", "").startswith("Combat"))
    quests = [[_flat(name), bool(SOFT.search(_flat(line)))] for line in named.get("quest", "").split("\n") for name in re.findall(r"\[\[([^\[\]|#]+)", line)]
    return json.dumps({
        "activity": _flat(named["activity"]), "kind": named.get("category", "").split("(")[0].strip(), "effort": named.get("intensity", ""),
        "members": named.get("members", "").lower() != "no", "must": must, "good": good, "quests": quests,
        "wild": bool(re.search(r"\{\{MMGWarning\|[^{}]*Wilderness", code)) or "wilderness" in named.get("location", "").lower(),
        "uses": uses, "gives": gives, "unclear_uses": uses_unclear, "unclear_gives": gives_unclear,
    }, ensure_ascii=False)
