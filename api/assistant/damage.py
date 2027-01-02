"""Damage per second of a weapon, with the formulas of the wiki ("Damage per second/Melee", "/Ranged", "/Magic").

It compares weapons for this player: his levels, and his best armour. No potions, no special attacks, and of bolts only the diamond effect.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from .player import STYLES, Player, amount

Gear = dict[str, Any]
Target = dict[str, Any]

# Without the name of a monster: an easy one, and a boss with a strong defence. Our own choice, near the middle of the wiki's numbers.
EASY: Target = {"name": "easy monster", "def": 70, "mage": 50, "amagic": 0, "size": 1, "kinds": [], **dict.fromkeys(("dstab", "dslash", "dcrush", "dmagic", "dlight", "dstandard", "dheavy"), 15)}
BOSS: Target = {"name": "boss", "def": 200, "mage": 200, "amagic": 60, "size": 3, "kinds": [], **dict.fromkeys(("dstab", "dslash", "dcrush", "dmagic", "dlight", "dstandard", "dheavy"), 80)}

# The best normal ammunition, by its ranged strength: dragon arrow, amethyst arrow, rune arrow, dragon bolts, runite bolts, dragon javelin, dragon dart.
ARROWS = ((r"twisted bow|dark bow|scorching bow|venator bow", 60), (r"magic|3rd age|yew comp", 55), (r"yew", 49), (r"maple", 31), (r"seercull", 49), (r"willow", 22), (r"oak", 16), (r"^(?:short|long)bow", 10))
# With diamond bolts (e): 10% of the hits ignore the defence and have a 15% higher maximum.
BOLTS = ((r"zaryte|armadyl|dragon (?:hunter )?crossbow", 122), (r"rune crossbow", 105), (r"adamant crossbow", 105), (r"karil", 55), (r"mithril crossbow", 82), (r"steel crossbow", 64), (r"iron crossbow", 46))
DIAMOND = (0.10, 1.15)
NO_AMMO = re.compile(r"crystal bow|faerdhinen|craw|webweaver", re.I)
# Max hit of the spell in the staff, from the Magic level.
STAVES: tuple[tuple[str, Callable[[int], int]], ...] = (
    (r"trident of the swamp", lambda m: m // 3 - 2), (r"trident of the seas", lambda m: m // 3 - 5), (r"sanguinesti", lambda m: m // 3), (r"tumeken's shadow", lambda m: m // 3 + 1),
    (r"eye of ayak", lambda m: m // 3 - 6), (r"warped sceptre", lambda m: (8 * m + 96) // 37), (r"accursed sceptre", lambda m: m // 3 - 6), (r"thammaron", lambda m: m // 3 - 8), (r"lithic", lambda m: max(10, m // 3 - 10)))
# More accuracy and damage against a kind of monster.
AGAINST = ((r"^dragon hunter lance", "dragon", 1.2, 1.2), (r"^dragon hunter crossbow", "dragon", 1.3, 1.25), (r"^dragon hunter wand", "dragon", 1.75, 1.4),
           (r"^(?:arclight|emberlight)", "demon", 1.7, 1.7), (r"^scorching bow", "demon", 1.3, 1.3), (r"^keris", "kalphite", 1.0, 1.33))
# These have an effect that is not in the numbers here.
MORE = re.compile(r"blood moon|dual macuahuitl|soulreaper|noxious|venator bow|colossal blade|tonalztics|saradomin sword|blade of saeldor|inquisitor's mace|karil|verac|dharok|guthan|torag|glacial temotli|sulphur blades|tecpatl|burning claws|eclipse", re.I)
SKIP = re.compile(r"chinchompas|salamander|unarmed|banner|gun|blaster|multi-style|bulwark", re.I)
CRYSTAL = {"crystal helm": (0.05, 0.025), "crystal body": (0.15, 0.075), "crystal legs": (0.10, 0.05)}


def _first(table: Any, name: str) -> Any:
    return next((value for pattern, value in table if re.search(pattern, name, re.I)), None)


def chance(attack: float, defence: float) -> float:
    return 1 - (defence + 2) / (2 * (attack + 1)) if attack > defence else attack / (2 * (defence + 1))


def prayers(style: str, player: Player) -> tuple[float, float]:
    """Accuracy and damage of the prayer that the player surely has. Scrolls are not sure."""
    levels = player.levels()
    prayer = levels.get("Prayer", 1)
    if style == "melee":
        text = player.prayer("melee")
        if "Piety" in text.split("Prayers for other")[0]:
            return 1.20, 1.23
        return (1.15, 1.15) if prayer >= 34 else (1.10, 1.10) if prayer >= 16 else (1.0, 1.0)
    return (1.15, 1.15 if style == "ranged" else 1.0) if prayer >= 45 else (1.10, 1.10 if style == "ranged" else 1.0) if prayer >= 27 else (1.0, 1.0)


def damage(name: str, weapon: Gear, style: str, player: Player, armour: dict[str, tuple[str, Gear]], target: Target, prayer: tuple[float, float]) -> tuple[float, str] | None:
    """Damage for one second, and the attack type. None: this program cannot calculate it."""
    levels, kind, speed = player.levels(), weapon.get("kind", ""), weapon.get("speed") or 0
    if not speed or SKIP.search(kind):
        return None
    worn = {slot: item for slot, item in armour.items() if not (slot == "shield" and weapon["slot"] == "2h") and slot not in ("weapon", "2h", "ammo")}
    add = lambda bonus: weapon[bonus] + sum(numbers[bonus] for _, numbers in worn.values())  # noqa: E731
    accuracy, power = prayer
    more_hit = more_damage = 1.0
    for pattern, kinds, hit, hurt in AGAINST:
        if kinds in target["kinds"] and re.search(pattern, name, re.I):
            more_hit, more_damage = hit, hurt
    necklace = worn.get("neck", ("", {}))[0].lower()
    if "undead" in target["kinds"] and re.match(r"salve amulet ?\((?:ei|i)\)", necklace) or ("undead" in target["kinds"] and style == "melee" and necklace.startswith("salve")):
        salve = 1.2 if "e" in necklace.split("(")[-1] else 7 / 6
        more_hit, more_damage = more_hit * salve, more_damage * salve
    if style == "magic":
        spell = _first(STAVES, name)
        if not spell:
            return None
        times = 3 if "shadow" in name.lower() else 1
        roll = (int(levels.get("Magic", 1) * accuracy) + 9) * (add("amagic") * times + 64) * more_hit
        most = int(int(spell(levels.get("Magic", 1)) * (1 + min(100, add("mdmg") * times) / 100)) * more_damage)
        return chance(int(roll), (target["mage"] + 9) * (target["dmagic"] + 64)) * most / 2 / (speed * 0.6), "magic"
    if style == "ranged":
        if weapon["arange"] <= 0 or kind not in ("bow", "crossbow", "thrown"):
            return None
        ammo = 0
        against = "dlight"
        if "crossbow" in kind or "crossbow" in name.lower():
            ammo, against = _first(BOLTS, name), "dheavy"
        elif "ballista" in name.lower():
            ammo, against = 150, "dheavy"
        elif kind == "bow":
            ammo, against = (0 if NO_AMMO.search(name) else _first(ARROWS, name)), "dstandard"
        elif "blowpipe" in name.lower():
            ammo = 35
        if ammo is None:
            return None  # unknown ammunition
        level = levels.get("Ranged", 1)
        if "faerdhinen" in name.lower() or name.lower().startswith("crystal bow"):
            for item, _ in worn.values():
                hit, hurt = CRYSTAL.get(item.lower(), (0, 0))
                more_hit, more_damage = more_hit + hit, more_damage + hurt
        if "twisted bow" in name.lower():
            magic = min(250, max(target["mage"], target["amagic"]))
            more_hit *= min(140, 140 + (3 * magic - 10) / 100 - (3 * magic / 10 - 100) ** 2 / 100) / 100
            more_damage *= min(250, 250 + (3 * magic - 14) / 100 - (3 * magic / 10 - 140) ** 2 / 100) / 100
        roll = (int(level * accuracy) + 8) * (add("arange") + 64) * more_hit
        most = int(int(0.5 + (int(level * power) + 8) * (add("rstr") + ammo + 64) / 640) * more_damage)
        hit = chance(int(roll), (target["def"] + 9) * (target[against] + 64)) * most / 2
        if against == "dheavy" and ammo >= 100 and ammo != 150:
            hit = DIAMOND[0] * most * DIAMOND[1] / 2 + (1 - DIAMOND[0]) * hit
        return hit / ((speed - 1) * 0.6), "ranged"
    most = int(int(0.5 + (int(levels.get("Strength", 1) * power) + 11) * (add("str") + 64) / 640) * more_damage)
    best = (0.0, "")
    for bonus, defence in (("astab", "dstab"), ("aslash", "dslash"), ("acrush", "dcrush")):
        if weapon[bonus] <= 0:
            continue
        hit = chance(int((int(levels.get("Attack", 1) * accuracy) + 8) * (add(bonus) + 64) * more_hit), (target["def"] + 9) * (target[defence] + 64))
        if "osmumten's fang" in name.lower() and bonus == "astab":
            hit = 1 - (1 - hit) ** 2  # it tries a second time
        hurt = most / 2
        if "scythe of vitur" in name.lower():
            hurt = sum(most // part / 2 for part in (1, 2, 4)[: min(3, max(1, target["size"]))])
        best = max(best, (hit * hurt / (speed * 0.6), bonus[1:]))
    return best if best[0] else None


def weapons(style: str, player: Player, everything: dict[str, Gear], stats: Callable[[str], Gear | None], price: Callable[[str], tuple[int, int] | None], target: Target | None, asked: list[tuple[str, Gear]] | None = None) -> str:
    """`asked`: the weapons that the player named. They come first, also if he has them or cannot use them."""
    own = player.items()
    levels = player.levels()
    coins = own.get("Coins", {}).get("quantity", 0) + 1000 * own.get("Platinum token", {}).get("quantity", 0)
    done = {str(q.get("name")): q.get("state") for q in (player.data.get("quests") or {}).get("entries") or []}
    prayer = prayers(style, player)
    attack, strength, factor = STYLES[style]

    def can(numbers: Gear) -> bool:
        return all(levels.get(skill, 99) >= level for skill, level in numbers["needs"].items()) and not any(done.get(quest) in ("NOT_STARTED", "IN_PROGRESS") for quest in numbers.get("quests", []))

    mine = {name: numbers for name in own if (numbers := everything.get(name) or stats(name)) and can(numbers)}
    armour: dict[str, tuple[str, Gear]] = {}
    for name, numbers in mine.items():
        value = max(numbers[a] for a in attack) + factor * numbers[strength] + 0.5 * numbers["prayer"]
        if numbers["slot"] not in ("weapon", "2h", "ammo") and value > 0 and (numbers["slot"] not in armour or value > armour[numbers["slot"]][1]["_value"]):
            armour[numbers["slot"]] = (name, {**numbers, "_value": value})
    targets = [target] if target else [EASY, BOSS]
    if target and "undead" in target["kinds"] and (salve := next((n for n in mine if n.lower().startswith("salve amulet(e")), None)):
        armour["neck"] = (salve, mine[salve])

    def both(name: str, numbers: Gear) -> tuple[float, list[float], str] | None:
        """With and without the crystal armour: it has lower numbers, but it helps the crystal bows."""
        sets = [armour]
        crystal = {numbers_["slot"]: (item, numbers_) for item, numbers_ in mine.items() if item.lower() in CRYSTAL}
        if crystal and re.search(r"faerdhinen|^crystal bow", name, re.I):
            sets.append({**armour, **crystal})
        results = [[damage(name, numbers, style, player, worn, t, prayer) for t in targets] for worn in sets]
        results = [r for r in results if all(r)]
        if not results:
            return None
        found = max(results, key=lambda r: sum(x[0] for x in r if x))
        speeds = [x[0] for x in found if x]
        return sum(speeds) / len(speeds), speeds, found[-1][1]  # type: ignore[index]

    def line(name: str, result: tuple[float, list[float], str], extra: str = "") -> str:
        numbers = " / ".join(f"{x:.{1 if x >= 1 else 2}f}" for x in result[1])
        return f"{name} ({result[2]}): {numbers}{extra}" + (" [also has an effect that is not in this number]" if MORE.search(name) else "")

    have = sorted(((r, name) for name, numbers in mine.items() if numbers["slot"] in ("weapon", "2h") and (r := both(name, numbers))), reverse=True)
    now = have[0][0][0] if have else 0.0
    have = [x for x in have if x[0][0] >= 0.7 * now]  # not his pickaxe
    ironman = player.alone
    ready, later, close, seen = [], [], [], set()
    for name, numbers in everything.items():
        if numbers["slot"] not in ("weapon", "2h") or name in own or not (cost := price(name)):
            continue
        if not numbers["needs"] and max(numbers[a] for a in attack) >= 40:
            continue  # the wiki text does not tell the level, so he possibly cannot use it
        allowed = can(numbers)
        result = both(name, numbers)
        if not result or result[0] < now * 1.03 or (key := (round(result[0], 2), result[2])) in seen and cost[0] > coins:
            continue
        seen.add(key)
        gain = f", {100 * (result[0] / now - 1):+.0f}%" if now else ""
        if allowed and ironman:
            ready.append((result[0], line(name, result, f"{gain}, worth {amount(cost[0])} coins")))
        elif allowed and cost[0] <= coins:
            ready.append((result[0], line(name, result, f"{gain}, {amount(cost[0])} coins, {max(1, round(100 * cost[0] / coins))}% of his money")))
        elif not allowed:
            short = {skill: level for skill, level in numbers["needs"].items() if levels.get(skill, 99) < level}
            if short and all(level - levels[skill] <= 5 for skill, level in short.items()) and not any(done.get(q) in ("NOT_STARTED", "IN_PROGRESS") for q in numbers.get("quests", [])):
                close.append((result[0], line(name, result, f"{gain}, {amount(cost[0])} coins{'' if ironman or cost[0] <= coins else ' (TOO EXPENSIVE now)'}, needs " + ", ".join(f"{level} {skill} (he has {levels[skill]})" for skill, level in short.items()))))
        else:
            later.append((result[0], line(name, result, f"{gain}, {amount(cost[0])} coins: TOO EXPENSIVE now")))
    what = f"against {target['name']}" if target else "against an easy monster / against a boss with strong defence"
    head = [f"{style.capitalize()} weapons for this player, calculated damage for one second {what}. With his levels and best armour, with good ammunition, without potions and special attacks."]
    if style == "ranged":
        head.append("Crossbows are calculated with diamond bolts (e). Ruby bolts (e) do even more while a boss has many hitpoints.")
    head.append("He HAS: " + ("; ".join(line(name, r) for r, name in have[:3]) if have else f"no {style} weapon that this program can calculate") + ".")
    for name, numbers in asked or []:
        result = both(name, numbers)
        if not result:
            head.append(f"{name}: this program cannot calculate it for {style}.")
            continue
        missing = [f"{level} {skill}" for skill, level in numbers["needs"].items() if levels.get(skill, 99) < level] + [q for q in numbers.get("quests", []) if done.get(q) in ("NOT_STARTED", "IN_PROGRESS")]
        cost = price(name)
        facts = [f"{100 * (result[0] / now - 1):+.0f}% against his best one"] if now else []
        facts.append("he HAS it" if any(re.sub(r" \(.*", "", n).lower() == re.sub(r" \(.*", "", name).lower() for n in own) else f"{amount(cost[0])} coins" if cost else "not on the Grand Exchange")
        if missing:
            facts.append("CANNOT USE YET: needs " + ", ".join(missing))
        head.append("ASKED: " + line(name, result, " (" + "; ".join(facts) + ")"))
    if ready:
        head.append(("Better, he has the levels. He must GET them himself, best first:\n" if ironman else "Better, and he can buy it now, best first:\n") + "\n".join(f"- {text}" for _, text in sorted(ready, reverse=True)[:5]))
    else:
        head.append(f"With {amount(coins)} coins, no weapon on the Grand Exchange is clearly better than the one that he has." if have and not ironman else "No weapon is clearly better than the one that he has." if have else f"With {amount(coins)} coins and his levels, this program found no {style} weapon on the Grand Exchange.")
    if close:
        head.append("Better, but he needs a few more levels first:\n" + "\n".join(f"- {text}" for _, text in sorted(close, reverse=True)[:3]))
    if later:
        head.append("Goals to save for:\n" + "\n".join(f"- {text}" for _, text in sorted(later, reverse=True)[:3]))
    if style == "magic":
        head.append("Only staves with their own spell are in this list, not normal spells.")
    return "\n".join(head)
