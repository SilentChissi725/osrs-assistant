"""Compares the requirements of an achievement diary with the player. The wiki page has them in its part "Overview"."""

from __future__ import annotations

import re

from search.query import Search

from .player import Player
from .quests import Quests

TIERS = ("easy", "medium", "hard", "elite")
NO_LEVEL = {"total", "level", "maxrefs", "quest", "combat"}


def _page(search: Search, wish: str) -> str | None:
    words = {w for w in re.findall(r"[a-z]+", wish.lower()) if w not in (*TIERS, "the", "diary", "diaries", "achievement", "task", "tasks", "and")}
    found = [title for title in search.ids if title.endswith(" Diary") and words & set(re.findall(r"[a-z]+", title.lower()))]
    return max(found, key=lambda title: len(words & set(re.findall(r"[a-z]+", title.lower()))), default=None)


def _tiers(search: Search, title: str) -> dict[str, str]:
    """The text of each level: "Hard= ... agility: 56 ... / Quest requirements Watchtower / Additional requirements ..."."""
    rows = search.db.execute("SELECT text FROM parts WHERE page = ? AND heading = 'Overview' ORDER BY id", (search.ids[title],))
    pieces = re.split(r"(?m)^(Easy|Medium|Hard|Elite)=\s*$", "\n".join(text for (text,) in rows))
    return {name.lower(): text for name, text in zip(pieces[1::2], pieces[2::2])}


def _one(tier: str, text: str, player: Player, quests: Quests) -> str:
    numbers, _, rest = text.partition("Quest requirements")
    levels = player.levels()
    needs = {"Prayer" if skill.startswith("prayer") else skill.strip().capitalize(): int(level)
             for skill, level in re.findall(r"([a-z]+(?: bonus)?): (\d+)", numbers) if skill not in NO_LEVEL}
    low = [f"{level} {skill} (player has {levels.get(skill, 0)})" for skill, level in needs.items() if levels.get(skill, 0) < level]
    fine = [f"{level} {skill}" for skill, level in needs.items() if levels.get(skill, 0) >= level and level > 10]
    full, _, more = rest.partition("Additional requirements")
    names = "|".join(re.escape(name) for name in sorted(quests.known, key=len, reverse=True))
    wanted = list(dict.fromkeys(re.findall(rf"(?<!\w)(?:{names})(?!\w)", full))) if names else []
    todo = [name for name in wanted if not quests.done(name)]
    lines = [f"{tier.capitalize()} level:",
             "- Levels that are too LOW: " + ("; ".join(low) or "none, all levels are high enough"),
             "- Levels that are high enough: " + (", ".join(fine) or "none needed"),
             "- Quests that are NOT finished: " + ("; ".join(name + (f" [needs {', '.join(short)}]" if (short := quests.short(name)) else "") for name in todo) or "none, all are finished"),
             "- Quests that are finished: " + (", ".join(name for name in wanted if name not in todo) or "none needed")]
    if more.strip():
        extra = re.sub(rf"(?<!\w)({names})(?!\w)", lambda m: f"{m[1]} ({'finished' if quests.done(m[1]) else 'NOT finished'})", " ".join(more.split("\n\n")[0].split()))
        lines.append("- Also: " + extra[:600])
    return "\n".join(lines)


def diary_check(search: Search, wish: str, player: Player, quests: Quests) -> tuple[str, str | None]:
    title = _page(search, wish)
    tiers = _tiers(search, title) if title else {}
    if not title or not tiers:
        return f'There is no diary "{wish}". Use search_wiki to find its correct name.', None
    asked = [tier for tier in TIERS if re.search(rf"\b{tier}\b", wish.lower()) and tier in tiers] or [tier for tier in TIERS if tier in tiers]
    words = title.removesuffix(" Diary")
    known = player.progress("diaries", words)
    return "\n".join([f"{title}, compared with this player. The wiki says which levels a boost can help with.", f"Finished tasks: {known}",
                      *(_one(tier, tiers[tier], player, quests) for tier in asked), "The items for each task are not checked. They are on the page " + title + "."]), title
