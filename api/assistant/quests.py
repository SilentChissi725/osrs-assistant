"""Compares the requirements of quests with the player. The language model only explains the result."""

from __future__ import annotations

import re
from typing import Any

from .player import Player

STATES = {"FINISHED": "finished", "IN_PROGRESS": "started, not finished", "NOT_STARTED": "not started"}


def _simple(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower().replace("'", "")).strip()


def _list(lines: list[str]) -> str:
    return "; ".join(line.rstrip(".;: ") for line in lines)


def _start(quest: dict[str, Any]) -> str:
    # The number of the floor is a picture on the wiki: "on the [floor] of Ardougne Castle".
    return quest["start"].replace(" on the of ", " in ")


class Quests:
    def __init__(self, known: dict[str, dict[str, Any]], player: Player | None) -> None:
        self.known = known
        self.player = player
        data = player.data if player else {}
        quests = data.get("quests") or {}
        self.states = {_simple(str(q.get("name"))): str(q.get("state")) for q in quests.get("entries") or []}
        self.levels = {**player.levels(), "Combat": data.get("combatLevel") or 0, "Quest": quests.get("questPoints") or 0} if player else {}

    def state(self, name: str) -> str | None:
        """None: the plugin did not give this quest."""
        found = self.states.get(_simple(name))
        if found is None and name == "Recipe for Disaster":
            found = self.states.get(_simple("Recipe for Disaster - Culinaromancer"))
        return found

    def done(self, name: str) -> bool:
        return self.state(name) == "FINISHED"

    def name(self, text: str) -> str | None:
        wish = _simple(text)
        names = {_simple(name): name for name in self.known}
        if wish in names:
            return names[wish]
        # "dragon slayer 2"
        roman = re.sub(r"\b[1-4]\b", lambda m: {"1": "i", "2": "ii", "3": "iii", "4": "iv"}[m.group()], wish)
        fits = [name for key, name in names.items() if key == roman or key.startswith(roman + " ") or (len(roman) > 5 and roman in key)]
        return min(fits, key=len, default=None)

    def short(self, name: str, only_start: bool = False) -> list[str]:
        """Levels that are too low."""
        lines = []
        for skill, (level, boost, start) in self.known[name]["levels"].items():
            if self.levels.get(skill, 0) < level and (start or not only_start):
                text = f"{level} quest points" if skill == "Quest" else f"{level} {skill}"
                lines.append(f"{text} (player has {self.levels.get(skill, 0)}{', a boost is permitted' if boost else ''})")
        return lines

    def before(self, name: str) -> list[str]:
        """All earlier quests that are not finished, the first ones first."""
        found: list[str] = []
        seen: set[str] = set()

        def walk(quest: str) -> None:
            for earlier in self.known.get(quest, {}).get("quests", []):
                if earlier in seen or self.done(earlier):
                    continue
                seen.add(earlier)
                walk(earlier)
                found.append(earlier)

        walk(name)
        return found

    def _items(self, items: list[list[Any]]) -> str:
        """Marks the items that the player has. A name on the wiki can be general: "A pickaxe"."""
        own = [name.lower() for name in self.player.items()] if self.player else []
        have, rest = [], []
        for text, links in items:
            names = [link.lower().split(" (")[0] for link in links[:1]]
            (have if any(name in item for name in names if len(name) > 2 for item in own) else rest).append(text[:110])
        if not own:
            return f"Items: {'; '.join(rest)}"
        return f"Items for the quest that the player HAS: {'; '.join(have) or 'none'}\nItems for the quest that he must still GET (not in his bank or inventory): {'; '.join(rest) or 'none'}"

    def check(self, text: str) -> tuple[str, str | None]:
        """The answer, and the wiki page."""
        name = self.name(text)
        if not name:
            return f'There is no quest "{text}". Use search_wiki to find its correct name.', None
        quest = self.known[name]
        lines = [f"Quest: {name}. {quest['difficulty']}, length {quest['length'].lower() or 'unknown'}. Start: {_start(quest)}"]
        state = self.state(name) if self.player else None
        if self.player:
            lines.append(f"State for this player: {STATES.get(state or '', 'unknown')}.")
        if state == "FINISHED":
            lines.append("The player finished this quest, so he has the levels and the earlier quests. If he says that he is doing it now, he possibly plays a different account: say this, and then answer his question.")
        elif self.player and self.levels:
            short, before = self.short(name), self.before(name) if self.states else []
            fine = [f"{level} {skill}" for skill, (level, _, _) in quest["levels"].items() if self.levels.get(skill, 0) >= level and skill != "Quest"]
            lines.append("Levels that are too LOW: " + ("; ".join(short) or "none, all levels are high enough") + ".")
            if fine:
                lines.append("Levels that are high enough: " + ", ".join(fine) + ".")
            if before:
                lines.append("Earlier quests that are NOT finished, in this order: " + "; ".join(
                    quest_name + (f" [needs {', '.join(low)}]" if (low := self.short(quest_name)) else "") for quest_name in before[:25]) + ".")
            elif self.states:
                lines.append("Earlier quests: all finished.")
            if not short and not before and self.states:
                lines.append("RESULT: the player can do this quest now, if the other requirements below are met.")
            else:
                lines.append("RESULT: the player can NOT finish this quest yet.")
            if before:
                lines.append(f"First quest to do: {before[0]}. Start: {_start(self.known[before[0]])}")
        else:
            lines.append("Levels: " + (", ".join(f"{level} {'quest points' if skill == 'Quest' else skill}" for skill, (level, _, _) in quest["levels"].items()) or "none") + ".")
            lines.append("Earlier quests: " + ("; ".join(quest["quests"]) or "none") + ".")
        if quest["other"] and state != "FINISHED":
            lines.append("Other requirements, not checked: " + _list(quest["other"]) + ".")
        if quest["items"]:
            lines.append(self._items(quest["items"]))
        if quest["recommended"]:
            lines.append("Recommended: " + _list(quest["recommended"])[:700] + ".")
        if quest["kills"]:
            lines.append("Must kill: " + _list(quest["kills"])[:500] + ".")
        lines.append(f'For the steps, read the page "{quest["page"]}/Quick guide".')
        return "\n".join(lines), quest["page"]

    def next(self) -> str:
        """Which quests the player can do now, and which are near."""
        if not self.states or not self.levels:
            return "The quests of this player are not known."
        started, ready, near = [], [], []
        for name, quest in self.known.items():
            state = self.state(name)
            if state is None or state == "FINISHED":
                continue  # Quests that the plugin does not know are possibly not in the game yet.
            short, before = self.short(name), self.before(name)
            entry = f"{name} ({quest['difficulty']}, {quest['length'].lower() or 'unknown length'})"
            if state == "IN_PROGRESS":
                started.append(entry + (f" [needs {', '.join(short)}]" if short else ""))
            elif not short and not before:
                ready.append(entry)
            elif len(short) + len(before) <= 2:
                near.append(f"{entry} [needs {', '.join(short + before)}]")
        return "\n".join((
            "Started, not finished: " + ("; ".join(started) or "none"),
            "Can start and finish now: " + ("; ".join(ready[:30]) or "none"),
            "Near, one or two things are missing: " + ("; ".join(near[:20]) or "none"),
        ))
