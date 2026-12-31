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

# Question, and a pattern that a good answer must have. "" = a person must read it.
QUESTIONS = [
    ("whats the best setup for vorkatn, non-melee", r"(?i)crossbow|blowpipe"),
    ("how many hitpoints does vorkath have", r"750"),
    ("can i wear a bcp", r"(?i)\byes\b|\bcan\b"),
    ("what level do i need for the whip and do i have it", r"70"),
    ("where do i get a fire cape", r"(?i)jad|fight cave"),
    ("what should i kill to make money, im kinda new to bossing", r""),
    ("can i start monkey madness 2", r"(?i)slayer|69"),
    ("how much is a dragon warhammer and can i afford it", r"(?i)no|not|can't|short|more"),
    ("whats the first step of dragon slayer 2", r"(?i)alec|kincade"),
    ("how do i train prayer cheaply", r"(?i)altar|bones|ashes"),
    ("hi, who are you?", r"(?i)wise old man"),
    ("what is the grumblor sword drop rate", r"(?i)not|no |don't|couldn't"),
]


def item(name: str, quantity: int = 1, value: int = 0) -> dict:
    return {"name": name, "quantity": quantity, "value": value}


LEVELS = {"Attack": 80, "Strength": 82, "Defence": 75, "Hitpoints": 84, "Ranged": 85, "Prayer": 70, "Magic": 80, "Slayer": 62, "Agility": 60,
          "Mining": 65, "Smithing": 62, "Crafting": 70, "Thieving": 61, "Construction": 50, "Farming": 60, "Herblore": 62, "Hunter": 58,
          "Woodcutting": 66, "Firemaking": 60, "Fishing": 65, "Cooking": 75, "Fletching": 70, "Runecraft": 50}
PLAYER = {
    "accountTypeName": "normal", "combatLevel": 102, "totalLevel": 1500,
    "skills": {name: {"level": level} for name, level in LEVELS.items()},
    "quests": {"finished": 140, "total": 209, "questPoints": 210, "entries": [
        {"name": "Dragon Slayer II", "state": "FINISHED"}, {"name": "Monkey Madness I", "state": "FINISHED"},
        {"name": "Monkey Madness II", "state": "NOT_STARTED"}, {"name": "The Grand Tree", "state": "FINISHED"}]},
    "bank": {"loaded": True, "items": [
        item("Coins", 9_500_000, 9_500_000), item("Bandos chestplate", 1, 18_000_000), item("Abyssal whip", 1, 1_300_000), item("Rune crossbow", 1, 9_000),
        item("Dragon crossbow", 1, 1_500_000), item("Black d'hide body", 1, 7_000), item("Black d'hide chaps", 1, 4_000), item("Archer helm", 1, 40_000),
        item("Salve amulet(ei)"), item("Ava's accumulator"), item("Barrows gloves"), item("Anti-dragon shield", 1, 20), item("Ruby dragon bolts (e)", 300, 700_000),
        item("Diamond bolts (e)", 500, 300_000), item("Ranger boots", 1, 32_000_000), item("Fire cape"), item("Dragon defender"), item("Archers ring", 1, 3_800_000),
        item("Shark", 400, 280_000), item("Prayer potion(4)", 60, 500_000), item("Extended super antifire(4)", 12, 200_000), item("Anti-venom+(4)", 9, 150_000),
        item("Trident of the seas"), item("Mystic robe top", 1, 70_000), item("Mystic robe bottom", 1, 46_000)]},
}


async def kills() -> str:
    return "Boss kills and raids, 1 hours old. A boss that is not here: never killed.\nBarrows Chests: 30 (learning)\nVorkath: 2 (beginner)"


async def main() -> int:
    wiki = Box(Path(os.environ.get("WIKI_FOLDER", "/data/Wiki")) / "search.db").fresh()
    prices = Prices(Path(os.environ.get("PRICES_FOLDER", "/data/Prices")))
    model = LlamaServer(os.environ.get("LLM_URL") or "http://127.0.0.1:8080")
    chosen = [(q, "") for q in sys.argv[1:]] or QUESTIONS
    good, times = 0, []
    for question, pattern in chosen:
        player = Player("Tester One", PLAYER, int(time.time()) - 600)
        print(f"\n=== {question}", flush=True)
        start = time.time()
        try:
            async for event in ask(model, Tools(wiki, player, prices, kills), player, question, []):
                if "plan" in event:
                    calls = "; ".join(f"{c['tool']} {json.dumps({k: v for k, v in c.items() if k != 'tool'})}" for c in event["lookups"])
                    print(f"  [{time.time() - start:.1f} s] understands: {event['plan']}\n           looks up: {calls or 'nothing more'}", flush=True)
                elif "answer" in event:
                    times.append(time.time() - start)
                    ok = bool(re.search(pattern, event["answer"]))
                    good += ok
                    print(f"  [{times[-1]:.1f} s] {'READ THIS' if not pattern else 'ok' if ok else 'CHECK'}: {event['answer']}\n           sources: {', '.join(s['title'] for s in event['sources'])}", flush=True)
        except ModelProblem as error:
            print(f"  PROBLEM: {error}")
    if times:
        print(f"\n{good} of {len(chosen)} have the expected words. Mean {sum(times) / len(times):.1f} s, slowest {max(times):.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
