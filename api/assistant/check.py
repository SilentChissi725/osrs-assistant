"""Shows how the language model thinks and answers. It uses an invented player, so the result has no personal data.

    docker exec OSRS-Assistant assistant-check            all questions
    docker exec OSRS-Assistant assistant-check "a question"
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

from search.query import Box

from .agent import ask
from .model import LlamaServer, ModelProblem
from .player import Player
from .prices import Prices
from .tools import Tools

# Questions of one conversation. For each: a pattern that a good answer has, and a pattern that is a mistake.
# "" = a person must read it.
TALKS = [
    [("whats the best setup for vorkatn, non-melee", r"(?i)accumulator", r"(?i)piety|fire cape"), ("and what potions do i bring", r"(?i)antifire", "")],
    [("how many hitpoints does vorkath have", r"750", "")],
    [("can i wear a bcp", r"(?i)\byes\b|\bcan\b", r"(?i)\bmember")],
    [("where do i get a fire cape", r"(?i)jad|fight cave", "")],
    [("what should i kill to make money, im kinda new to bossing", r"", r"(?i)corporeal|graardor|twisted bow")],
    [("can i start monkey madness 2", r"(?i)69", r"(?i)70 crafting.{0,30}(?:missing|too low)"), ("which of those items do i have already", r"(?i)pickaxe|hammer", ""), ("ok and which quest should i do first then", "", "")],
    [("how do i start enlightened journey", r"(?i)auguste", ""), ("ok i talked to him, whats the next step", "", r"(?i)all (?:the )?(?:necessary |required )?items")],
    [("how do i start garden of tranquillity", r"(?i)ellamaria", ""), ("i talked to the wise old man, what now", r"(?i)range of colou?rs", ""), ("ive done the quiz what now?", r"(?i)lyra", r"(?i)range of colou?rs|you have:|still to get"), ("the onions are growing, what can i do while i wait", r"(?i)kragen", "")],
    [("whats the first step of dragon slayer 2", r"(?i)finished|completed|done", r"(?i)need to reach")],
    [("im doing dragon quest 2, what items do i need to bring?", r"(?is)(?:finished|completed).*seal of passage", "")],
    [("what do i need for song of the elves", r"(?i)mourning", ""), ("how do i start the first quest i am missing", r"(?i)lathas", "")],
    [("what quests can i do right now", "", r"(?i)work on your experience")],
    [("how much is a dragon warhammer and can i afford it", r"(?i)no|not|can't|short|more|sell", "")],
    [("how do i train prayer cheaply", r"(?i)altar|bones|ashes", r"(?i)already (?:have|completed|finished).{0,60}(?:84|kingdom divided)")],
    [("hi, who are you?", r"(?i)wise old man", "")],
    [("what is the grumblor sword drop rate", r"(?i)not|no |don't|couldn't", "")],
]
# The invented player finished all quests, except these.
NOT_FINISHED = ("Garden of Tranquillity", "Monkey Madness II", "Song of the Elves", "Mourning's End Part II", "Mourning's End Part I", "Regicide", "Roving Elves", "Enlightened Journey",
                "The Eyes of Glouphrie", "Desert Treasure II - The Fallen Empire", "While Guthix Sleeps", "The Path of Glouphrie", "King's Ransom", "Making History",
                "Sins of the Father", "A Kingdom Divided", "Secrets of the North", "The Garden of Death", "Swan Song", "Grim Tales", "Cold War", "Making Friends with My Arm")


def item(name: str, quantity: int = 1, value: int = 0) -> dict:
    return {"name": name, "quantity": quantity, "value": value}


LEVELS = {"Attack": 80, "Strength": 82, "Defence": 75, "Hitpoints": 84, "Ranged": 85, "Prayer": 70, "Magic": 80, "Slayer": 62, "Agility": 60,
          "Mining": 65, "Smithing": 62, "Crafting": 70, "Thieving": 61, "Construction": 50, "Farming": 60, "Herblore": 62, "Hunter": 58,
          "Woodcutting": 66, "Firemaking": 60, "Fishing": 65, "Cooking": 75, "Fletching": 70, "Runecraft": 50}
PLAYER = {
    "accountTypeName": "normal", "combatLevel": 102, "totalLevel": 1500,
    "skills": {name: {"level": level} for name, level in LEVELS.items()},
    "bank": {"loaded": True, "items": [
        item("Coins", 9_500_000, 9_500_000), item("Bandos chestplate", 1, 18_000_000), item("Abyssal whip", 1, 1_300_000), item("Rune crossbow", 1, 9_000),
        item("Dragon crossbow", 1, 1_500_000), item("Black d'hide body", 1, 7_000), item("Black d'hide chaps", 1, 4_000), item("Archer helm", 1, 40_000),
        item("Salve amulet(ei)"), item("Ava's accumulator"), item("Barrows gloves"), item("Anti-dragon shield", 1, 20), item("Ruby dragon bolts (e)", 300, 700_000),
        item("Diamond bolts (e)", 500, 300_000), item("Ranger boots", 1, 32_000_000), item("Fire cape"), item("Dragon defender"), item("Archers ring", 1, 3_800_000),
        item("Shark", 400, 280_000), item("Prayer potion(4)", 60, 500_000), item("Extended super antifire(4)", 12, 200_000), item("Anti-venom+(4)", 9, 150_000),
        item("Trident of the seas"), item("Mystic robe top", 1, 70_000), item("Mystic robe bottom", 1, 46_000),
        item("Rune pickaxe (Members)", 1, 18_000), item("Tinderbox"), item("Spade"), item("Rope (Members)", 4), item("Hammer"), item("Pestle and mortar (Members)"), item("Steel platebody", 1, 1_000)]},
}


async def kills() -> str:
    return "Boss kills and raids, 1 hours old. A boss that is not here: never killed.\nBarrows Chests: 30 (learning)\nVorkath: 2 (beginner)"


async def ready(model: LlamaServer, wiki: Box) -> bool:
    """After an update, the wiki program makes the search file again, and the model starts."""
    for turn in range(40):
        problem = "the wiki search" if not wiki.fresh() else ""
        try:
            await model.plan([{"role": "user", "content": "hello"}], {"type": "object", "properties": {}, "additionalProperties": False})
        except ModelProblem:
            problem = problem or "the language model"
        if not problem:
            return True
        if turn % 6 == 0:
            print(f"Waiting for {problem}. After an update this takes about a minute ...", flush=True)
        await asyncio.sleep(5)
    print("Still not ready. Look at the lines [wiki] and [model] in the log of the container.")
    return False


async def main() -> int:
    box = Box(Path(os.environ.get("WIKI_FOLDER", "/data/Wiki")) / "search.db")
    prices = Prices(Path(os.environ.get("PRICES_FOLDER", "/data/Prices")))
    model = LlamaServer(os.environ.get("LLM_URL") or "http://127.0.0.1:8080")
    if not await ready(model, box):
        return 1
    wiki = box.fresh()
    quests = [{"name": name, "state": "NOT_STARTED" if name in NOT_FINISHED else "FINISHED"} for name in wiki.quests()]
    data = {**PLAYER, "quests": {"finished": len(quests) - len(NOT_FINISHED), "total": len(quests), "questPoints": 240, "entries": quests}}
    talks = [[(q, "", "") for q in sys.argv[1:]]] if sys.argv[1:] else TALKS  # your own questions are one conversation
    good, total, first, times = 0, 0, [], []
    for talk in talks:
        history: list[tuple[str, str]] = []
        pages: list[str] = []
        places: dict = {}
        for question, must, wrong in talk:
            player = Player("Tester One", data, int(time.time()) - 600)
            tools = Tools(wiki, player, prices, kills)
            tools.places = places
            print(f"\n=== {'(follow-up) ' if history else ''}{question}", flush=True)
            start, begun, total = time.time(), False, total + 1
            try:
                async for event in ask(model, tools, player, question, history, pages, next(reversed(places), "")):
                    if "plan" in event:
                        calls = "; ".join(f"{c['tool']} {json.dumps({k: v for k, v in c.items() if k != 'tool'})}" for c in event["lookups"])
                        print(f"  [{time.time() - start:.1f} s] {event['plan']}\n           looks up: {calls or 'nothing more'}", flush=True)
                    elif "text" in event and not begun:
                        begun = True
                        first.append(time.time() - start)
                    elif "answer" in event:
                        times.append(time.time() - start)
                        text = event["answer"]
                        ok = bool(re.search(must, text)) and not (wrong and re.search(wrong, text))
                        good += ok
                        mark = "CHECK" if not ok else "READ THIS" if not must else "ok"
                        print(f"  [{times[-1]:.1f} s, first word after {first[-1]:.1f} s] {mark}: {text}\n           sources: {', '.join(s['title'] for s in event['sources'])}", flush=True)
                        history.append((question, text))
                        places = {**places, **tools.given}
                        pages = list(dict.fromkeys([*tools.read, *pages]))[:5]
            except ModelProblem as error:
                print(f"  PROBLEM: {error}")
    if times:
        print(f"\n{good} of {total} pass the word check. First word after {sum(first) / len(first):.1f} s, full answer after {sum(times) / len(times):.1f} s (mean), {max(times):.1f} s (slowest)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
