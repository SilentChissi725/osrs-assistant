"""Which money making methods fit this player, with the profit at the prices of now."""

from __future__ import annotations

import re
from typing import Any, Callable

from .bosses import difficulty
from .player import Player, amount
from .prices import Prices

KINDS = {"any": r"", "afk": r"", "combat": r"Combat", "combat for beginners": r"Combat", "skilling": r"Skilling|Processing|Collecting|Cooking|Hunter|Farming|Minigame"}
SHOWN = 12
EXPERT = 5  # the same for a boss that needs experience
FAR = 10  # so many levels below the recommended level is too early for this method


def _worth(rows: list[list[Any]], prices: Prices, selling: bool) -> tuple[float, list[str]]:
    total, unknown = 0.0, []
    for name, count, fixed in rows:
        if fixed is None and name.lower() == "coins":
            fixed = 1
        if fixed is None:
            price = prices.exact(name)
            if not price:
                unknown.append(name)
                continue
            fixed = price[1] - min(5_000_000, price[1] // 50) if selling else price[0]  # 2% tax for the seller
        total += count * fixed
    return total, unknown


def _fit(method: dict[str, Any], player: Player, far: int = FAR) -> tuple[bool, list[str]]:
    """If the player can do it, and what he must know about it."""
    levels = {**player.levels(), "Combat": player.data.get("combatLevel") or 126}
    notes = []
    if any(levels.get(skill, 99) < level for skill, level in method["must"].items()):
        return False, []
    low = {skill: level for skill, level in method["good"].items() if levels.get(skill, 99) < level}
    if any(level - levels[skill] > far for skill, level in low.items()):
        return False, []
    if low:
        notes.append("recommended: " + ", ".join(f"{level} {skill}" for skill, level in low.items()))
    states = {re.sub(r"\W+", " ", str(q.get("name")).lower()): q for q in (player.data.get("quests") or {}).get("entries") or []}
    for name, soft in method["quests"]:
        quest = states.get(re.sub(r"\W+", " ", name.lower()))
        if quest and quest.get("state") != "FINISHED":
            if not soft and quest.get("state") != "IN_PROGRESS":
                return False, []
            notes.append(f"needs the quest {quest['name']}: the player did not finish it")
    return True, notes


def money_makers(methods: list[dict[str, Any]], player: Player | None, prices: Prices, kind: str,
                 stats: Callable[[str], dict[str, Any] | None] = lambda name: None) -> tuple[str, dict[str, str]]:
    found = []
    groups = False
    items = player.items() if player else {}
    own = {name.lower() for name in items}
    coins = items.get("Coins", {}).get("quantity", 0)
    for method in methods:
        combat = method["kind"].startswith("Combat")
        if not re.match(KINDS[kind], method["kind"]) or (method["unclear_uses"] and not combat):
            continue  # Without the price of a supply, the profit would look much too good.
        hard = difficulty(method["title"], method["kind"]) if combat else ""
        if kind == "combat for beginners" and (hard != "good for a beginner" or method["wild"]):
            continue
        if kind == "afk" and (method["effort"] != "Low" or method["wild"]):
            continue
        if hard == "very difficult alone":
            groups = True
            continue  # The model suggested the Corporeal Beast to a beginner.
        fits, notes = _fit(method, player, EXPERT if hard == "for players with boss experience" else FAR) if player else (True, [])
        if not fits:
            continue
        gain, _ = _worth(method["gives"], prices, selling=True)
        cost, unknown = _worth(method["uses"], prices, selling=False)
        if gain <= cost or (unknown and not combat):
            continue
        if cost:
            notes.insert(0, f"supplies cost {amount(cost)}" + (", more than the player has" if player and cost > coins else ""))
        weapon = re.search(r"\((.+)\)$", method["title"])
        if player and weapon and weapon.group(1).lower() not in own and stats(weapon.group(1)):
            continue  # "Killing the Giant Mole (Twisted bow)": a different method without it is better advice.
        if method["wild"]:
            notes.append("in the Wilderness: other players can kill you there")
        if hard:
            notes.insert(0, hard)
        found.append((gain - cost, method, notes))
    if not found:
        return "No method found. Possibly the price log has no prices yet.", {}
    found.sort(key=lambda entry: -entry[0])
    lines, titles, seen = [], {}, set()
    for profit, method, notes in found:
        # "Killing Zulrah" and "Killing Zulrah (max efficiency)" are one idea.
        idea = re.sub(r"\s*\(.*", "", method["title"])
        if idea in seen:
            continue
        seen.add(idea)
        titles[method["title"]] = "https://oldschool.runescape.wiki/w/" + method["title"].replace(" ", "_").replace("?", "%3F")
        lines.append(f"{method['activity']} [{method['kind']}, effort {method['effort'] or 'unknown'}]: about {amount(profit)} for one hour"
                     + (f" ({'; '.join(notes)})" if notes else "") + f". Page: {method['title']}")
        if len(lines) == SHOWN:
            break
    head = "Methods for the levels and quests of this player, best profit first. The numbers are for a player who does it well, so a beginner makes less. Loot of bosses depends on luck. The levels and quests are checked already, the gear and the buy limits are not. \"recommended\" levels are higher than the levels of the player. Effort High means many clicks and full attention, so it is NOT afk. Effort Low is relaxed:"
    if player and player.alone:
        head = "This player cannot sell on the Grand Exchange, so these profits are NOT real for him. They only show which items have a value. See the ironman guide below:"
        lines = lines[:4]
    if groups:
        lines.append("Not in this list: fights that are normally done in a group, for example the Corporeal Beast, Nex, General Graardor and raids.")
    return head + "\n" + "\n".join(lines), titles
