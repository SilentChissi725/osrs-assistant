"""Writes into a wiki text what this player does not have yet: "84 Magic [TOO HIGH: the player has 80]".

Without the marks, the small model read "with 84 Magic and A Kingdom Divided complete" and told a player with 80 Magic that he has both.
"""

from __future__ import annotations

import re

from .player import Player
from .quests import Quests

SKILLS = "Attack|Strength|Defence|Ranged|Prayer|Magic|Runecraft|Construction|Hitpoints|Agility|Herblore|Thieving|Crafting|Fletching|Slayer|Hunter|Mining|Smithing|Fishing|Cooking|Firemaking|Woodcutting|Farming|Sailing"
# "+10 Prayer", "20 Magic damage" and "50 Hitpoints restored" are not levels.
NOT_A_LEVEL = r"(?! (?:damage|bonus|xp|experience|points?|potions?|accuracy|attack|strength|defence|per|each|restored|left|remaining|caps?e?|drain))"
BEFORE = re.compile(rf"(?<![\d.,+\-/x%])\b([1-9]\d)\+? ({SKILLS})\b{NOT_A_LEVEL}(?: level)?")
AFTER = re.compile(rf"\b({SKILLS}) (?:level )?(?:of |needed: |required: )?(?:at least )?([1-9]\d)\b(?![\d%.,]\d|%)")


def mark(text: str, player: Player | None, quests: Quests | None) -> str:
    if not player:
        return text
    levels = player.levels()

    def level(match: re.Match[str], skill: str, number: str) -> str:
        have = levels.get(skill)
        return match.group() if have is None or have >= int(number) else f"{match.group()} [TOO HIGH: the player has {have}]"

    text = BEFORE.sub(lambda m: level(m, m[2], m[1]), text)
    text = AFTER.sub(lambda m: level(m, m[1], m[2]), text)
    if quests:
        open_quests = [name for name in quests.known if quests.state(name) in ("NOT_STARTED", "IN_PROGRESS") and name in text]
        # The longest names first: "Monkey Madness II" has "Monkey Madness I" in it.
        if open_quests:
            names = "|".join(re.escape(name) for name in sorted(open_quests, key=len, reverse=True))
            text = re.sub(rf"(?<![\w/])({names})(?![\w/])(?! \[)", r"\1 [quest NOT finished by the player]", text)
    return text
