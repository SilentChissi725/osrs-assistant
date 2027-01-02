"""Shows how the language model thinks and answers. It uses an invented player, so the result has no personal data.

    docker exec OSRS-Assistant assistant-check            all questions
    docker exec OSRS-Assistant assistant-check players    questions of real players, for four accounts
    docker exec OSRS-Assistant assistant-check "a question"
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator

from search.query import Box, Search

from . import player_questions
from .agent import Model, ask
from .model import LlamaServer, ModelProblem
from .player import Player
from .prices import Prices
from .tools import Tools

# Questions of one conversation. For each: a pattern that a good answer has, and a pattern that is a mistake.
# "" = a person must read it.
TALKS = [
    [("whats the best setup for vorkatn, non-melee", r"(?i)accumulator", r"(?i)piety|fire cape"), ("and what potions do i bring", r"(?i)antifire", "")],
    [("how many hitpoints does vorkath have", r"750", r"(?i)\b(?:hat|der|und|ist)\b")],
    [("wie viele hitpoints hat vorkath?", r"(?is)750.*\b(?:hat|der|die|und|ist|nach)\b|\bhat\b.*750", "")],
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


@dataclass
class Result:
    question: str
    follow_up: bool
    must: str
    answer: str = ""
    problem: str = ""
    good: bool = False
    first_word: float = 0.0
    seconds: float = 0.0
    plans: list[tuple[float, str, list[dict]]] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    numbers: list[str] = field(default_factory=list)  # results with prices, which nobody can look up later

    @property
    def mark(self) -> str:
        return "PROBLEM" if self.problem else "CHECK" if not self.good else "ok" if self.must else "READ THIS"


class Noted(Tools):
    """Keeps the results with prices."""

    def __init__(self, *args) -> None:
        super().__init__(*args)
        self.numbers: list[str] = []

    async def run(self, call: dict) -> str:
        text = await super().run(call)
        if call["tool"] in ("prices", "money_makers", "weapons", "upgrades"):
            self.numbers.append(text[:2500])
        return text


def test_data(wiki: Search, kind: str = "normal") -> dict:
    """`kind`: an account type, or a name in player_questions.accounts."""
    quests = [{"name": name, "state": "NOT_STARTED" if name in NOT_FINISHED else "FINISHED"} for name in wiki.quests()]
    middle = {**PLAYER, "accountTypeName": "normal", "quests": {"finished": len(quests) - len(NOT_FINISHED), "total": len(quests), "questPoints": 240, "entries": quests}}
    return player_questions.accounts(middle, list(wiki.quests())).get(kind, {**middle, "accountTypeName": kind})


async def talk_with(model: Model, wiki: Search, prices: Prices, talk: list[tuple[str, str, str]], kind: str = "normal") -> AsyncIterator[Result]:
    """The questions of one conversation. Gives each answer when it is there."""
    data = test_data(wiki, kind)
    history: list[tuple[str, str]] = []
    pages: list[str] = []
    places: dict = {}
    for question, must, wrong in talk:
        player = Player("Tester One", data, int(time.time()) - 600)
        tools = Noted(wiki, player, prices, kills)
        tools.places = places
        result = Result(question, bool(history), must)
        start = time.time()
        try:
            async for event in ask(model, tools, player, question, history, pages, next(reversed(places), "")):
                now = time.time() - start
                if "plan" in event:
                    result.plans.append((now, event["plan"], event["lookups"]))
                elif "text" in event and not result.first_word:
                    result.first_word = now
                elif "answer" in event:
                    result.seconds, result.answer = now, event["answer"]
                    result.sources = [s["title"] for s in event["sources"]]
                    result.good = bool(re.search(must, result.answer)) and not (wrong and re.search(wrong, result.answer))
                    history.append((question, result.answer))
                    places = {**places, **tools.given}
                    pages = list(dict.fromkeys([*tools.read, *pages]))[:5]
        except ModelProblem as error:
            result.problem = str(error)
        result.numbers = tools.numbers
        yield result


def report(result: Result) -> str:
    lines = [f"=== {'(follow-up) ' if result.follow_up else ''}{result.question}"]
    for now, meaning, calls in result.plans:
        text = "; ".join(f"{c['tool']} {json.dumps({k: v for k, v in c.items() if k != 'tool'}, ensure_ascii=False)}" for c in calls)
        lines.append(f"  [{now:.1f} s] {meaning}\n           looks up: {text or 'nothing more'}")
    if result.problem:
        lines.append(f"  PROBLEM: {result.problem}")
    else:
        lines.append(f"  [{result.seconds:.1f} s, first word after {result.first_word:.1f} s] {result.mark}: {result.answer}\n           sources: {', '.join(result.sources)}")
    return "\n".join(lines)


def summary(results: list[Result]) -> str:
    done = [r for r in results if not r.problem]
    if not done:
        return "No answers."
    times = [r.seconds for r in done]
    return (f"{sum(r.good for r in done)} of {len(results)} pass the word check. First word after {sum(r.first_word for r in done) / len(done):.1f} s, "
            f"full answer after {sum(times) / len(done):.1f} s (mean), {max(times):.1f} s (slowest)")


async def main() -> int:
    box = Box(Path(os.environ.get("WIKI_FOLDER", "/data/Wiki")) / "search.db")
    prices = Prices(Path(os.environ.get("PRICES_FOLDER", "/data/Prices")))
    model = LlamaServer(os.environ.get("LLM_URL") or "http://127.0.0.1:8080")
    if not await ready(model, box):
        return 1
    wiki = box.fresh()
    if sys.argv[1:] == ["players"]:
        talks = player_questions.QUESTIONS
    else:
        talks = [("normal", [(q, "", "") for q in sys.argv[1:]])] if sys.argv[1:] else [("normal", talk) for talk in TALKS]  # your own questions are one conversation
    players = talks is player_questions.QUESTIONS
    if players:
        print(f"{sum(len(talk) for _, talk in talks)} questions. This takes about 10 minutes.", flush=True)
    results, kept = [], []
    for number, (kind, talk) in enumerate(talks):
        if len(talks) > 1 and (number == 0 or talks[number - 1][0] != kind):
            kept.append(f"\n######## Account: {kind}")
            print(kept[-1], flush=True)
        async for result in talk_with(model, wiki, prices, talk, kind):
            results.append(result)
            kept.append("\n" + report(result) + "".join(f"\n  NUMBERS: {text}" for text in result.numbers))
            print("\n" + report(result), flush=True)
    print("\n" + summary(results))
    if players:
        file = Path(os.environ.get("CHECK_FOLDER", "/data/Check")) / "players.txt"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(summary(results) + "\n" + "\n".join(kept) + "\n", "utf-8")
        print(f"All answers, with the numbers that the model saw, are in {file.name}, in the folder Check.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
