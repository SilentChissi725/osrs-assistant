"""Compares the requirements of quests with the player. The language model only explains the result."""

from __future__ import annotations

import re
from typing import Any, Callable

from .player import Player, amount

STATES = {"FINISHED": "finished", "IN_PROGRESS": "started, not finished", "NOT_STARTED": "not started"}

FAR = 6  # with more missing levels and quests than this, a list of 30 items does not help
BOOST = 3  # Common boosts, such as a stew or a potion, give at least this.
# Different items for the same work.
SAME = {"saw": ("crystal saw", "amy's saw"), "hammer": ("imcando hammer",), "secateurs": ("magic secateurs",), "rope": ("bow rope",)}


def _simple(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower().replace("'", "")).strip()


def _list(lines: list[str]) -> str:
    return "; ".join(line.rstrip(".;: ") for line in lines)


def _start(quest: dict[str, Any]) -> str:
    # The number of the floor is a picture on the wiki: "on the [floor] of Ardougne Castle".
    return quest["start"].replace(" on the of ", " in ")


def _together(text: str, names: list[str]) -> bool:
    """If a line asks for more than one thing at the same time."""
    main = re.sub(r"\(.*", "", text.lower())
    for name in names:
        main = main.replace(name.lower(), "x")
    return not re.search(r"\bor\b|/", main) and bool(re.search(r",|\band\b", main))


class Quests:
    def __init__(self, known: dict[str, dict[str, Any]], player: Player | None, price: Callable[[str], tuple[int, int] | None] = lambda name: None) -> None:
        self.known = known
        self.player = player
        self.price = price
        self.must: dict[str, list[list[str]]] = {"has": [], "get": []}  # items that the answer must not forget
        self.own: dict[str, int] = {}
        for name, item in (player.items() if player else {}).items():
            name = re.sub(r"\s*\(\d+\)$", "", name.lower())  # "Watering can(8)"
            self.own[name] = self.own.get(name, 0) + item["quantity"]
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

    def _count(self, names: list[str], exact: bool) -> int:
        """How many the player has of these items together."""
        total = 0
        for own, number in self.own.items():
            for name in names:
                low = name.lower()
                # "axe" is a group: "Rune axe" is good, "Rune pickaxe" is not. "Uncut dragonstone" is not a dragonstone.
                if own == low or own in SAME.get(low, ()) or (not exact and re.search(rf"(?<!\w){re.escape(low)}s?$", own)):
                    total += number
                    break
        return total

    def absent(self, name: str) -> list[str]:
        """The names of the items that the player does not have, for the steps that need them."""
        if not self.own:
            return []
        return [item["names"][0] for item in self.known[name]["items"] if item["exact"] and not item["later"] and self._count(item["names"], True) < item["count"]]

    def chain(self, name: str) -> str:
        """All quests that come before this one, for "do I need X for Y"."""
        seen: list[str] = []

        def walk(quest: str) -> None:
            for earlier in self.known.get(quest, {}).get("quests", []):
                if earlier not in seen:
                    walk(earlier)
                    seen.append(earlier)

        walk(name)
        seen = list(dict.fromkeys(seen))
        state = f" ({STATES.get(self.state(name) or '', 'state unknown')} by the player)" if self.player else ""
        return f"It needs the quest {name}{state}." + (f" {name} needs ALL these quests before: {', '.join(seen)}." if seen else "")

    def missing(self, name: str) -> str:
        """Short, for the steps. The player can also have these items in a place that the plugin does not see."""
        if not self.own or self.state(name) == "FINISHED":
            return ""
        absent = [item["text"][:60] for item in self.known[name]["items"] if item["exact"] and not item["later"] and self._count(item["names"], True) < item["count"]]
        return f"Items for this quest that the player does NOT have in his data: {_list(absent)}. The data is {self.player.old()}." if absent else "The player has the items for this quest."

    def _items(self, items: list[dict[str, Any]]) -> str:
        if not self.own:
            return "Items: " + _list([item["text"][:110] for item in items])
        have, get, later, unsure = [], [], [], []
        for item in items:
            text, names, count = item["text"][:110], item["names"], item["count"]
            number = self._count(names, item["exact"])
            if number and len(names) > 1 and _together(text, names) and not all(self._count([name], item["exact"]) for name in names):
                unsure.append(text)  # "Black full helm, platebody and platelegs": he has only some of them.
            elif number >= count:
                have.append(text)
                self.must["has"].append([name for name in names if self._count([name], item["exact"])] or names)
            elif item["later"]:
                later.append(text)
            elif item["exact"]:
                cost = "" if self.player.alone else self._cost(names, count - number)
                get.append(text + (f" [has only {number}]" if number else "") + cost)
                self.must["get"].append(names)
            else:
                unsure.append(text)
        lines = [f"The item data is {self.player.old()}.", f"Items for the quest that the player HAS: {_list(have) or 'none'}", f"Items for the quest that he must still GET: {_list(get) or 'none'}"]
        if later:
            lines.append(f"Items that he gets during the quest: {_list(later)}")
        if unsure:
            lines.append(f"Not clear, the player must CHECK this himself: {_list(unsure)}")
        return "\n".join(lines)

    def _cost(self, names: list[str], count: int) -> str:
        found = [price[0] for name in names if (price := self.price(name))]
        return f" [about {amount(min(found) * count)} coins]" if found else ""

    def forgotten(self, reply: str) -> str:
        """A small model sometimes leaves one item out of a long list. This gives the line that is missing."""
        low = reply.lower()
        lines = []
        for kind, title in (("has", "You also have"), ("get", "You also need")):
            names = self.must[kind]
            absent = [n for n in names if not any(all(word.rstrip("s") in low for word in name.lower().split()) for name in n)]
            # Only if the answer is a list of these items at all.
            if absent and len(names) - len(absent) >= max(2, len(names) / 2):
                lines.append(f"**{title}:** {', '.join(' or '.join(n[:3]) for n in absent)}")
        return "\n".join(lines)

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
        far = state != "FINISHED" and self.player and self.levels and len(self.short(name)) + len(self.before(name) if self.states else []) > FAR
        if far:
            lines.append(f"He is FAR from this quest. Do not list items now: say what he must do first. The quest needs {len(quest['items'])} items later.")
        elif quest["items"]:
            lines.append(self._items(quest["items"]))
        if quest["recommended"] and not far:
            lines.append("Recommended: " + _list(quest["recommended"])[:700] + ".")
        if quest["kills"]:
            lines.append("Must kill: " + _list(quest["kills"])[:500] + ".")
        lines.append("For the steps, use quest_steps.")
        return "\n".join(lines), quest["page"]

    def next(self) -> str:
        """Which quests the player can do now, and which are near."""
        if not self.states or not self.levels:
            return "The quests of this player are not known."
        missing = {name for name in self.known if self.state(name) in ("NOT_STARTED", "IN_PROGRESS")}  # None: possibly not in the game yet.
        before = {name: self.before(name) for name in missing}
        started, ready, boost, near = [], [], [], []
        for name in missing:
            quest = self.known[name]
            opens = sorted(other for other in missing if name in before[other])
            facts = [f"difficulty {quest['difficulty']}", f"length {quest['length'].lower() or 'unknown'}", f"{quest['points']} quest points"]
            if opens:
                facts.append(f"necessary for {', '.join(opens[:4])}" + (f" and {len(opens) - 4} more" if len(opens) > 4 else ""))
            order = (-len(opens), name)
            entry = f"{name} ({'; '.join(facts)})"
            short = self.short(name)
            gaps = [quest["levels"][skill][0] - self.levels.get(skill, 0) for skill in quest["levels"] if self.levels.get(skill, 0) < quest["levels"][skill][0]]
            if self.state(name) == "IN_PROGRESS":
                started.append((order, entry + (f" [needs {', '.join(short)}]" if short else "")))
            elif not short and not before[name]:
                ready.append((order, entry))
            elif not before[name] and max(gaps) <= BOOST and all("boost is permitted" in text for text in short):
                boost.append((order, f"{entry} [{', '.join(short)}]"))
            elif len(short) + len(before[name]) <= 2:
                near.append((order, f"{name} [needs {', '.join(short + before[name])}]"))

        def lines(found: list[tuple[Any, str]], most: int) -> str:
            shown = [text for _, text in sorted(found)[:most]]
            return "\n- ".join(["", *shown]) + (f"\n- and {len(found) - most} more" if len(found) > most else "") if found else " none"

        return "\n".join((
            "Started, not finished:" + lines(started, 10),
            "Can start and finish now, the ones that open the most other quests first:" + lines(ready, 20),
            f"Can finish now with a small temporary boost (at most {BOOST} levels):" + lines(boost, 8),
            "Near, one or two things are missing:" + lines(near, 12),
        ))
