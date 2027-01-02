"""What the assistant knows about the account of a player, as short text for the language model.

Give the effect of a fact, not only its name: "ironman" alone did not stop the model from saying "buy it".
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable

TYPES = {
    "ironman": "ironman: cannot use the Grand Exchange or trade, must get every item himself",
    "hardcore_ironman": "hardcore ironman: cannot use the Grand Exchange or trade, and loses the status after one death. Safety is most important",
    "ultimate_ironman": "ultimate ironman: cannot use the Grand Exchange, trade or a bank",
    "group_ironman": "group ironman: cannot use the Grand Exchange, trades only with the own group",
    "hardcore_group_ironman": "hardcore group ironman: cannot use the Grand Exchange, trades only with the own group, deaths cost lives of the group",
    "unranked_group_ironman": "unranked group ironman: cannot use the Grand Exchange, trades only with the own group",
}
STYLES = {
    # Attack bonuses of the style, the strength bonus, and how much it counts.
    "melee": (("astab", "aslash", "acrush"), "str", 1.2),
    "ranged": (("arange",), "rstr", 1.6),
    "magic": (("amagic",), "mdmg", 5.0),
}
# Prayer level, Defence level, name, and what it needs. The best one first.
PRAYERS = {
    "melee": ((70, 70, "Piety", "the quest King's Ransom"), (60, 65, "Chivalry", "the quest King's Ransom"), (34, 1, "Ultimate Strength and Incredible Reflexes", "")),
    "ranged": ((74, 70, "Rigour", "a scroll from the Chambers of Xeric"), (62, 1, "Deadeye", "a scroll from the Royal Titans"), (44, 1, "Eagle Eye", "")),
    "magic": ((77, 70, "Augury", "a scroll from the Chambers of Xeric"), (63, 1, "Mystic Vigour", "a scroll from the Royal Titans"), (45, 1, "Mystic Might", "")),
}
SUPPLIES = re.compile(r"(?i)^(?:prayer pot|super restore|sanfew|saradomin brew|stamina|super combat|super att|super str|super def|ranging pot|magic pot|bastion|battlemage|divine "
                      r"|anti|extended|superantipoison|guthix rest|blighted|shark|manta|anglerfish|dark crab|cooked karambwan|monkfish|sea turtle|tuna potato|lobster|swordfish|pineapple pizza|cooked)")
SLOTS = ("head", "cape", "neck", "ammo", "weapon", "2h", "shield", "body", "legs", "hands", "feet", "ring")


def age(seconds: float) -> str:
    if seconds < 3600:
        return f"{max(1, round(seconds / 60))} minutes old"
    return f"{round(seconds / 3600)} hours old" if seconds < 172_800 else f"{round(seconds / 86_400)} days old"


def amount(value: float) -> str:
    for size, sign in ((1e9, "b"), (1e6, "m"), (1e3, "k")):
        if value >= size:
            return f"{value / size:.1f}{sign}"
    return str(int(value))


def fits_style(name: str, effect: str, style: str) -> bool:
    """A sentence about ranged does not help a melee setup."""
    low = effect.lower()
    if style != "ranged" and re.search(r"crystal bow|bow of faerdhinen", low):
        return False  # crystal armour
    named = {s for s in STYLES if s in low or (s == "ranged" and "bolt" in name.lower())}
    return not named or style in named


def only_against(name: str, effect: str) -> str:
    """Items that help only in some fights. Without this, the Salve amulet was "the best" against Jad."""
    low = f"{name} {effect}".lower()
    if re.match(r"salve amulet", low):
        return "undead monsters"
    if re.match(r"(?:black mask|slayer helmet|\w+ slayer helmet)", low):
        return "the monsters of his Slayer task"
    found = re.search(r"(?:against|fighting|versus|to) (undead|dragons?|draconic|demons?|demonic|kalphites?|vampyres?|revenants?)\b", low)
    return {"d": "demons" if found[1].startswith("demon") else "dragons", "k": "kalphites", "v": "vampyres", "r": "revenants", "u": "undead monsters"}[found[1][0]] if found else ""


class Player:
    def __init__(self, rsn: str, data: dict[str, Any], taken: int, clock: Callable[[], float] = time.time) -> None:
        self.rsn, self.data, self.taken, self.clock = rsn, data, taken, clock

    def old(self) -> str:
        return age(self.clock() - self.taken)

    def levels(self) -> dict[str, int]:
        skills = self.data.get("skills") or {}
        return {name: s["level"] for name, s in skills.items() if isinstance(s, dict) and isinstance(s.get("level"), int)}

    @property
    def alone(self) -> bool:
        """An ironman account of any type: no Grand Exchange."""
        return "ironman" in str(self.data.get("accountTypeName"))

    def items(self) -> dict[str, dict[str, Any]]:
        """All items that the player has, with the number, the places and the value."""
        found: dict[str, dict[str, Any]] = {}
        for place, box in self.data.items():
            if not isinstance(box, dict) or not isinstance(box.get("items"), list) or place in ("grandExchange",):
                continue
            for item in box["items"]:
                if not isinstance(item, dict) or not item.get("name") or not item.get("quantity"):
                    continue
                # On a free-to-play world, the game writes "Rake (Members)". It is the same item.
                title = re.sub(r" \(Members\)$", "", item["name"])
                entry = found.setdefault(title, {"quantity": 0, "places": [], "value": 0})
                entry["quantity"] += item["quantity"]
                entry["value"] += item.get("value") or 0
                name = re.sub(r"(?<!^)([A-Z])", r" \1", place).lower()
                if name not in entry["places"]:
                    entry["places"].append(name)
        return found

    def card(self) -> str:
        """Always in front of the question. Short, because the model reads it each time."""
        data, levels = self.data, self.levels()
        kind = str(data.get("accountTypeName") or "normal")
        lines = [f"Player: {self.rsn}. Account: {TYPES.get(kind, kind.replace('_', ' '))}. This data is {age(self.clock() - self.taken)}."]
        if levels:
            lines.append(f"Levels: {', '.join(f'{name} {level}' for name, level in levels.items())}. Combat {data.get('combatLevel', '?')}, total {data.get('totalLevel', '?')}.")
        quests = data.get("quests")
        if isinstance(quests, dict):
            lines.append(f"Quests: {quests.get('finished', '?')} of {quests.get('total', '?')} finished, {quests.get('questPoints', '?')} quest points.")
        items = self.items()
        bank = data.get("bank") or {}
        if bank.get("loaded") or bank.get("items"):
            coins = items.get("Coins", {}).get("quantity", 0) + 1000 * items.get("Platinum token", {}).get("quantity", 0)
            lines.append(f"Money: {amount(coins)} coins. All items together: about {amount(sum(i['value'] for i in items.values()))}.")
        else:
            lines.append("Bank: not known. The player must open it one time in the game.")
        task = ((data.get("slayer") or {}).get("currentTask")) or {}
        if task.get("hasTask") and task.get("name"):
            lines.append(f"Slayer task: {task.get('amountRemaining')} {task['name']} from {task.get('assignedMasterName') or 'a master'}.")
        regions = (data.get("achievementDiaries") or {}).get("regions") or []
        done = [f"{r.get('name')} {tier}" for r in regions if isinstance(r, dict) for tier in ("elite", "hard", "medium", "easy") if (r.get(tier) or {}).get("complete")]
        best = {name.rsplit(" ", 1)[0]: name for name in reversed(done)}
        if best:
            lines.append("Diaries finished up to: " + ", ".join(sorted(best.values())) + ".")
        return "\n".join(lines)

    def find(self, words: str, title: Callable[[str], str | None] = lambda name: None) -> str:
        """Items by name. More than one name: "shark, prayer potion". `title` knows the nicknames: "bcp"."""
        items = self.items()
        if not items:
            return "No items known. The player must open the bank one time in the game."
        if words.strip().lower() in ("", "all", "everything", "bank", "items", "my items"):
            top = sorted(items.items(), key=lambda i: -i[1]["value"])[:30]
            return "The most valuable items of the player: " + "; ".join(f"{name} x{i['quantity']} ({amount(i['value'])})" for name, i in top)
        lines = []
        for wish in [w.strip().lower() for w in re.split(r"[,;/]| and | or ", words) if w.strip()][:15]:
            hits: list[tuple[str, dict[str, Any]]] = []
            for text in (wish, (title(wish) or "").lower()):
                parts = [p.rstrip("s") for p in re.findall(r"[a-z0-9'()+]+", text)]
                hits = hits or [(name, i) for name, i in items.items() if parts and all(p in name.lower() for p in parts)]
            hits.sort(key=lambda h: (len(h[0]), h[0]))
            lines.append(f"{wish}: " + ("; ".join(f"{name} x{i['quantity']} ({', '.join(i['places'])})" for name, i in hits[:8]) or "the player does not have it"))
        return "\n".join(lines)

    def gear(self, style: str, stats: Callable[[str], dict[str, Any] | None], each: int = 4) -> str:
        """The best gear that the player has for each slot, by its bonuses. Special effects do not count here."""
        attack, strength, factor = STYLES[style]
        levels = self.levels()
        slots: dict[str, list[tuple[float, str]]] = {}
        special: list[str] = []
        for name in self.items():
            numbers = stats(name)
            if not numbers:
                continue
            hit = max(numbers[a] for a in attack)
            power = numbers[strength]
            value = hit + factor * power + 0.5 * numbers["prayer"] + 0.02 * sum(numbers[d] for d in ("dstab", "dslash", "dcrush", "dmagic", "drange"))
            if numbers["slot"] in ("weapon", "2h") and hit <= 0:
                continue
            low = [f"{level} {skill}" for skill, level in numbers["needs"].items() if levels.get(skill, 99) < level]
            kind = max(attack, key=lambda a: numbers[a])[1:] if style == "melee" and hit else style
            facts = [f"{kind.replace('arange', 'ranged')} {hit:+}"] if hit else []
            if power:
                facts.append(f"{'magic damage' if style == 'magic' else 'strength'} +{power}{'%' if style == 'magic' else ''}")
            if numbers["prayer"] > 0:
                facts.append(f"prayer +{numbers['prayer']}")
            if low:
                facts.append(f"CANNOT WEAR YET: needs {', '.join(low)}")
                value -= 1000
            if power <= 0 and (hit < 0 or (hit == 0 and numbers["prayer"] <= 0)):
                value -= 500  # It only gives defence, or belongs to a different style. Only if there is nothing else.
                facts.insert(0, f"no {style} bonus")
            if numbers.get("effect") and fits_style(name, numbers["effect"], style):
                facts.append("EFFECT: " + numbers["effect"])
                if only := only_against(name, numbers["effect"]):
                    special.append(f"{name} ({numbers['slot']}): better ONLY against {only}. {numbers['effect']}")
                    if hit <= 0 and power <= 0:
                        continue  # useless in all other fights
                else:
                    value += 30  # The player must see it, also if a different item has better numbers.
            slots.setdefault(numbers["slot"], []).append((value, f"{name} ({', '.join(facts)})"))
        for slot, found in slots.items():
            useful = [entry for entry in found if entry[0] > -400 or "CANNOT WEAR" in entry[1]]
            slots[slot] = useful or sorted(found, reverse=True)[:1]
        lines = []
        for slot in (s for s in SLOTS if s in slots):
            best, *others = [text for _, text in sorted(slots[slot], reverse=True)[:each]]
            if f"(no {style} bonus" in best:
                lines.append(f"{slot}: nothing that helps {style}. He can wear {best}")
                continue
            word = "nothing to wear yet" if "CANNOT WEAR" in best else "USE"
            lines.append(f"{slot}: {word} {best}" + (f". Other: {'; '.join(others)}" if others else ""))
        if not lines:
            return f"The player has no {style} gear, or the bank is not known."
        if "2h" in slots and ("shield" in slots or "weapon" in slots):
            (_, both), (_, one) = max(slots["2h"]), max(slots.get("weapon", [(-9999.0, "")]))
            first = both if max(slots["2h"])[0] >= max(slots.get("weapon", [(-9999.0, "")]))[0] else one
            lines.append(f"A 2h weapon needs both hands: NO shield with it. By numbers, his best {style} weapon is {first.split(' (')[0]}{', so no shield' if first == both else ', with the shield'}.")
        return "\n".join([f"The {style} gear that the player HAS, for each slot. USE = his best item for {style}:", *lines, *special, self.prayer(style), self.supplies()])

    def upgrades(self, style: str, everything: dict[str, dict[str, Any]], price: Callable[[str], tuple[int, int] | None], each: int = 3,
                 stats: Callable[[str], dict[str, Any] | None] = lambda name: None) -> str:
        """Better gear that the player can wear and buy now, by its numbers. Not weapons: their speed and effects decide."""
        attack, strength, factor = STYLES[style]
        levels, own = self.levels(), self.items()
        coins = own.get("Coins", {}).get("quantity", 0) + 1000 * own.get("Platinum token", {}).get("quantity", 0)

        def worth(numbers: dict[str, Any]) -> float:
            return max(numbers[a] for a in attack) + factor * numbers[strength] + 0.5 * numbers["prayer"]

        # "Bow of faerdhinen (c)" is on the page "Bow of Faerdhinen": `stats` knows such names.
        mine = {name: numbers for name in own if (numbers := everything.get(name) or stats(name))}
        now: dict[str, tuple[float, str]] = {}
        for name in own:
            numbers = mine.get(name)
            if numbers and all(levels.get(s, 99) >= n for s, n in numbers["needs"].items()):
                now[numbers["slot"]] = max(now.get(numbers["slot"], (0.0, "")), (worth(numbers), name))
        # With a bow in both hands, the best shield is useless.
        weapons = [now[slot] + (slot,) for slot in ("2h", "weapon") if slot in now]
        two_hands = max(weapons)[1] if weapons and max(weapons)[2] == "2h" else ""
        # A Crystal body has lower numbers than a Masori body, but it makes the Bow of faerdhinen stronger.
        keep: dict[str, str] = {}
        for slot, (_, name) in now.items():
            effect = mine[name].get("effect", "") if name else ""
            partner = next((item for item in own if item != name and len(item) > 6 and re.sub(r" \(.*", "", item).lower() in effect.lower()
                            and mine.get(item, {}).get("slot") in ("weapon", "2h")), None)
            if partner and fits_style(name, effect, style):
                keep[slot] = f"KEEP {name}, because he has {partner}: {effect}"
        found: dict[str, list[tuple[float, str]]] = {}
        for name, numbers in everything.items():
            slot = numbers["slot"]
            if slot in ("weapon", "2h", "ammo") or name in own or any(levels.get(s, 99) < n for s, n in numbers["needs"].items()):
                continue
            if slot in keep or (slot == "shield" and two_hands):
                continue
            have, old = now.get(slot, (0.0, ""))
            gain = worth(numbers) - have
            if gain < 1 or not (cost := price(name)) or cost[0] > coins:
                continue
            # The difference, and not only the number of the new item: a ring with +10 looked good next to one with +8.
            kind = max(attack, key=lambda a: numbers[a])
            before = mine.get(old, {})
            changes = [(f"{kind[1:] if style == 'melee' else style} accuracy", numbers[kind] - before.get(kind, 0)),
                       ("magic damage" if style == "magic" else "strength", numbers[strength] - before.get(strength, 0)), ("prayer", numbers["prayer"] - before.get("prayer", 0))]
            facts = ", ".join(f"{change:+} {what}" for what, change in changes if change) + (", SMALL gain" if gain < 8 else "")
            found.setdefault(slot, []).append((gain, f"{name} ({facts}) price {amount(cost[0])} coins, then he has {amount(coins - cost[0])} left" + (f", instead of {old}" if old else ", the slot is empty now")))
        if not found:
            return "\n".join([*keep.values(), *([f"No shields: his best {style} weapon, {two_hands}, needs both hands."] if two_hands else [])]) + f"\nWith {amount(coins)} coins, nothing on the Grand Exchange is clearly better than the {style} gear of the player. Saving for a weapon is possibly the best."
        order = sorted(found, key=lambda slot: -max(found[slot])[0])
        return (f"Better {style} gear that the player can wear and buy with {amount(coins)} coins, the largest gain first. In ( ) is the change against his item of now. Weapons are not in this list, and quests for an item are not checked:\n"
                + "\n".join(f"{slot}: " + "; ".join(text for _, text in sorted(found[slot], reverse=True)[:each]) for slot in order) + "".join(f"\n{text}" for text in keep.values())
                + (f"\nNo shields in this list: his best {style} weapon, {two_hands}, needs both hands." if two_hands else ""))

    def prayer(self, style: str) -> str:
        levels = self.levels()
        can = [(name, needs) for prayer, defence, name, needs in PRAYERS[style] if levels.get("Prayer", 1) >= prayer and levels.get("Defence", 1) >= defence]
        texts = []
        for name, needs in can:
            if "King's Ransom" in needs:
                state = next((q.get("state") for q in (self.data.get("quests") or {}).get("entries") or [] if q.get("name") == "King's Ransom"), None)
                if state == "NOT_STARTED":
                    continue
            texts.append(name + (f" (only if the player has it from {needs})" if needs else ""))
            if not needs:
                break
        return f"Prayers for {style}, best first: {'; '.join(texts) or 'none at this level'}. Prayers for other styles do nothing for {style}."

    def supplies(self) -> str:
        found = sorted(((i["quantity"], name) for name, i in self.items().items() if SUPPLIES.match(name) and "dragon shield" not in name.lower()), reverse=True)
        return "Potions and food that the player has: " + ("; ".join(f"{name} x{count}" for count, name in found[:25]) or "none found")

    def progress(self, about: str, words: str, title: Callable[[str], str | None] = lambda name: None) -> str:
        data = self.data
        if about == "quests" and words:
            words = title(words) or words
        wish = [w for w in re.findall(r"[a-z0-9']+", words.lower()) if w not in ("the", "of", "quest", "quests", "diary", "and", "my", "all")]
        fits = lambda name: not wish or any(w in name.lower() for w in wish)  # noqa: E731
        if about == "quests":
            entries = (data.get("quests") or {}).get("entries") or []
            if not entries:
                return "The quests of the player are not known."
            states = {"FINISHED": "finished", "IN_PROGRESS": "started, not finished", "NOT_STARTED": "not started"}
            exact = [e for e in entries if words and words.strip().lower() == str(e.get("name", "")).lower()]
            chosen = exact or [e for e in entries if fits(str(e.get("name", ""))) and (wish or e.get("state") != "FINISHED")]
            return "\n".join(f"{e['name']}: {states.get(e.get('state'), 'unknown')}" for e in chosen[:60]) or "No quest with that name."
        if about == "diaries":
            regions = (data.get("achievementDiaries") or {}).get("regions") or []
            lines = [f"{r['name']}: " + ", ".join(f"{t} {'finished' if (r.get(t) or {}).get('complete') else str((r.get(t) or {}).get('tasksCompleted', '?')) + ' of ' + str((r.get(t) or {}).get('tasksTotal', '?'))}" for t in ("easy", "medium", "hard", "elite")) for r in regions if fits(r.get("name", ""))]
            return "\n".join(lines) or "The diaries of the player are not known."
        if about == "combat achievements":
            tiers = (data.get("combatAchievements") or {}).get("tiers") or []
            lines = [f"{t['name']}: {t.get('completed')} of {t.get('total')}" for t in tiers]
            if wish:
                lines += [f"{task['name']} ({t['name']}): {'done' if task.get('completed') else 'not done'}" for t in tiers for task in t.get("tasks", []) if fits(task.get("name", ""))][:25]
            return "\n".join(lines) or "The combat achievements of the player are not known."
        slayer = data.get("slayer") or {}
        task = slayer.get("currentTask") or {}
        now = f"{task.get('amountRemaining')} of {task.get('initialAmount')} {task.get('name')} left, from {task.get('assignedMasterName')}" if task.get("hasTask") else "no task now"
        unlocks = [re.sub(r"(?<!^)([A-Z])", r" \1", k).lower() for k, v in (slayer.get("unlocks") or {}).items() if v]
        return f"Slayer: {now}. Points: {slayer.get('points', '?')}. Tasks in a row: {slayer.get('tasksCompletedStreak', '?')}. Unlocked: {', '.join(unlocks) or 'nothing'}." if slayer else "The Slayer data of the player is not known."
