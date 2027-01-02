"""Questions in the style of real players, for four invented accounts.

The subjects come from public question threads and guides: what next, which weapon, money for a new player, Barrows gloves, which slayer master.
The words are our own. Start with: assistant-check players
"""

from __future__ import annotations

from typing import Any

Talk = list[tuple[str, str, str]]  # question, what a good answer has, what is a mistake

BUY = r"(?i)buy (?:it|one|them|an?|the) [^.]{0,40}grand exchange"

QUESTIONS: list[tuple[str, Talk]] = [
    ("new", [("started about two weeks ago, what should i do next?", "", r"(?i)vorkath|zulrah|dragon slayer ii")]),
    ("new", [("whats the best melee weapon i can use right now", r"(?i)adamant|mithril|rune", r"(?i)whip|fang|dragon scimitar (?:is|now)")]),
    ("new", [("how do i make money as a new player", "", r"(?i)vorkath|zulrah|graardor|titans")]),
    ("new", [("which quests should i do first", "", r"(?i)monkey madness ii|song of the elves")]),
    ("new", [("how do i get barrows gloves and am i close?", r"(?i)recipe for disaster", ""), ("ok which part do i start with", r"(?i)cook", "")]),
    ("new", [("what even is a pure", r"(?i)defen[cs]e", "")]),
    ("middle", [("returning player here, what should i focus on with this account", "", "")]),
    ("middle", [("should i buy a fang or keep my whip", r"(?i)fang", ""), ("and which one is better against general graardor", r"(?i)fang|whip", "")]),
    ("middle", [("is it worth it to turn my whip into a tentacle", r"(?i)tentacle", "")]),
    ("middle", [("i want a better ranged weapon, max 5m", r"(?i)blowpipe|crossbow|ballista|shortbow", r"(?i)buy [^.]{0,30}twisted bow")]),
    ("middle", [("fastest way from 80 to 90 magic?", "", "")]),
    ("middle", [("something afk i can do while working, like motherlode mine", "", r"(?i)vorkath|zulrah")]),
    ("middle", [("do i really need desert treasure for barrows gloves", r"(?i)yes|need|require|finished|completed", "")]),
    ("middle", [("which slayer master should i use", r"(?i)duradel|nieve|steve|konar|chaeldar", "")]),
    ("middle", [("whats a good boss to learn first", "", r"(?i)start with (?:the )?(?:corporeal|nex|general graardor)")]),
    ("middle", [("how do i beat jad", r"(?i)protect from|pray", "")]),
    ("middle", [("am i missing anything for the hard ardougne diary", "", "")]),
    ("high", [("is the blowpipe better than my bowfa for zulrah", r"(?i)bow of faerdhinen|bowfa", "")]),
    ("high", [("best weapon i can buy for cerberus", r"(?i)fang|rapier|bludgeon|macuahuitl|arclight|emberlight", r"(?i)buy [^.]{0,30}scythe")]),
    ("high", [("is a dhcb worth it for vorkath if i already have bowfa", r"(?i)dragon hunter crossbow", "")]),
    ("high", [("what should i upgrade first with my money", "", r"(?i)twisted buckler|masori body")]),
    ("high", [("tbow or scythe first?", r"(?i)twisted bow", "")]),
    ("high", [("am i ready for toa", r"(?i)tombs of amascut|beneath cursed sands", "")]),
    ("ironman", [("whats the next weapon i should go for", "", BUY)]),
    ("ironman", [("how do i get a dragon defender", r"(?i)warriors.? guild|cyclop", BUY)]),
    ("ironman", [("easiest way to get a good ranged weapon", "", BUY)]),
    ("ironman", [("where do i get ranarrs", r"(?i)farm|seed|drop|herb", BUY)]),
]


def accounts(middle: dict[str, Any], quests: list[str]) -> dict[str, dict[str, Any]]:
    """`middle`: the normal account of assistant-check. `quests`: the names of all quests."""
    def item(name: str, quantity: int = 1, value: int = 0) -> dict[str, Any]:
        return {"name": name, "quantity": quantity, "value": value}

    def states(done: set[str] | None) -> dict[str, Any]:
        entries = [{"name": name, "state": "FINISHED" if done is None or name in done else "NOT_STARTED"} for name in quests]
        finished = sum(e["state"] == "FINISHED" for e in entries)
        return {"finished": finished, "total": len(entries), "questPoints": 300 if done is None else 2 * finished, "entries": entries}

    first = {"Cook's Assistant", "Sheep Shearer", "Romeo & Juliet", "Doric's Quest", "Goblin Diplomacy", "Vampyre Slayer", "Waterfall Quest"}
    low = {"Attack": 32, "Strength": 35, "Defence": 30, "Hitpoints": 34, "Ranged": 31, "Prayer": 22, "Magic": 33, "Mining": 30, "Smithing": 29, "Fishing": 30, "Cooking": 32, "Woodcutting": 35}
    new = {
        "accountTypeName": "normal", "combatLevel": 38, "totalLevel": 480,
        "skills": {name: {"level": low.get(name, 12)} for name in middle["skills"]}, "quests": states(first),
        "bank": {"loaded": True, "items": [item("Coins", 85_000, 85_000), item("Mithril scimitar", 1, 700), item("Steel platebody", 1, 1_000), item("Steel platelegs", 1, 500),
                                           item("Steel full helm", 1, 300), item("Leather boots"), item("Maple shortbow", 1, 100), item("Mithril arrow", 300, 3_000), item("Trout", 90, 2_000),
                                           item("Dragon bones", 100, 250_000), item("Air rune", 800, 4_000), item("Mind rune", 500, 1_500)]},
    }
    names = ("Bow of faerdhinen (c)", "Crystal body", "Crystal helm", "Crystal legs", "Amulet of fury", "Necklace of anguish", "Occult necklace", "Fighter torso", "Bandos tassets",
             "Abyssal whip", "Dragon defender", "Trident of the Swamp", "Barrows gloves", "Ava's assembler", "Fire cape", "Primordial boots", "Warrior ring", "Slayer helmet (i)")
    high = {
        "accountTypeName": "normal", "combatLevel": 126, "totalLevel": 2_050, "skills": {name: {"level": 99 if name in low and name != "Mining" else 85} for name in middle["skills"]},
        "quests": states(None),
        "bank": {"loaded": True, "items": [item("Coins", 60_000_000, 60_000_000), *(item(name) for name in names), item("Shark", 500, 400_000), item("Prayer potion(4)", 200, 1_600_000)]},
    }
    return {"new": new, "middle": middle, "high": high, "ironman": {**middle, "accountTypeName": "ironman"}}
