"""The numbers of items that a player can wear: slot, needed levels and bonuses."""

from __future__ import annotations

import json
import re

from .clean import _args, _find

BONUSES = ("astab", "aslash", "acrush", "amagic", "arange", "dstab", "dslash", "dcrush", "dmagic", "drange", "str", "rstr", "mdmg", "prayer")
COMBAT = "Attack|Strength|Defence|Ranged|Magic|Prayer|Hitpoints|Slayer"


def _needs(code: str) -> dict[str, int]:
    """The levels are only in the text at the start: "requires 70 [[Attack]]", "an [[Attack]] level of 70"."""
    name = re.search(r"^.{0,40}'''", code, re.M)
    text = code[name.start() if name else 0:].split("\n==")[0][:2500]
    text = re.sub(r"\{\{SCP\|(\w+)\|(\d+)[^}]*\}\}", r"\2 \1", text, flags=re.I)
    text = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]]*)\]\]", r"\1", text)
    for sentence in re.split(r"(?<=[.])\s", text):
        needs: dict[str, int] = {}
        if not re.search(r"requir|\bneed", sentence, re.I):
            continue
        # "70 Ranged and Defence": the number is for both.
        for level, skills in re.findall(rf"(\d{{1,2}}) ((?:(?:{COMBAT})(?:, | and |, and )?)+)", sentence):
            for skill in re.findall(COMBAT, skills):
                needs.setdefault(skill, int(level))
        for skill, level in re.findall(rf"({COMBAT}) level of (?:at least )?(\d{{1,2}})", sentence):
            needs.setdefault(skill, int(level))
        if needs:
            return needs
    return {}


def _effect(code: str) -> str:
    """The sentence about a special effect: "a 20% increase in accuracy and damage when fighting undead monsters"."""
    name = re.search(r"^.{0,40}'''", code, re.M)
    text = code[name.start() if name else 0:]
    passive = re.search(r"\n==+ *(?:Passive|Special) effects? *==+\n(.{0,1500})", text, re.S | re.I)
    for part in (text.split("\n==")[0][:3500], passive.group(1) if passive else ""):
        part = re.sub(r"<!--.*?-->|<ref[^>]*/>|<ref.*?</ref>|\[\[File:[^\n]*", "", part, flags=re.S | re.I)
        for _ in range(4):
            part = re.sub(r"\{\{[^{}]*\}\}", "", part)
        part = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]]*)\]\]", r"\1", part).replace("'''", "").replace("''", "")
        for sentence in re.split(r"(?<=[.])\s", part):
            sentence = re.sub(r"\{\{.*", "", sentence, flags=re.S)
            if re.search(r"\d%", sentence) and re.search(r"accura|damage", sentence, re.I) and not re.search(r"special attack|chance|\bset\b|player-killing", sentence, re.I):
                return " ".join(re.split(r"\n", sentence.strip())[-1].split())[:230]
    return ""


def gear(code: str) -> tuple[str, str, str, str] | None:
    """An item can have more versions. Then the best one counts: charged, not broken."""
    box = _find(code, "Infobox Bonuses")
    if not box:
        return None
    _, _, named = _args(re.sub(r"\[\[|\]\]", "", box[2:-2]))
    versions = sorted({m.group(1) for name in named if (m := re.fullmatch(r"[a-z]+(\d+)", name))}) or [""]
    best: dict[str, int] = {}
    for version in versions:
        now = {}
        for bonus in BONUSES:
            value = re.match(r"\s*([+-]?\d+)", named.get(bonus + version, named.get(bonus, "0")))
            now[bonus] = int(value.group(1)) if value else 0
        if not best or sum(now.values()) > sum(best.values()):
            best = now
    slot = next((named[k] for k in ("slot", "slot1") if named.get(k)), "").lower()
    return (slot, json.dumps(_needs(code)), json.dumps(best), _effect(code)) if slot else None
