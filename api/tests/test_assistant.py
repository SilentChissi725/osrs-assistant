"""The model is a script here. How a real model answers is measured on the server: assistant-check."""

import json
import tempfile
import unittest
import zlib
from pathlib import Path

import duckdb
import sqlite3
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from assistant.agent import ask
from assistant.check import PLAYER
from assistant.model import LlamaServer, ModelProblem
from assistant.player import Player
from assistant.prices import Prices
from assistant.tools import FORMS, GUIDE, MAX_RESULT, Tools
from assistant.web import Assistant, app
from search.index import build
from search.query import Box

NOW = 1_798_700_000
SAMPLE = json.loads((Path(__file__).parents[2] / "tests/samples/account-example.json").read_text("utf-8"))


def gear(slot: str, text: str, **bonuses: int) -> str:
    return f"{text}\n{{{{Infobox Bonuses|slot = {slot}|{'|'.join(f'{k} = {v}' for k, v in bonuses.items())}}}}}"


PAGES = {
    "Vorkath": "'''Vorkath''' is a dragon with 750 hitpoints.",
    "Vorkath/Strategies": "==Equipment==\nUse a crossbow with ruby bolts.\n==The fight==\nWalk from the acid. " + "Walk again. " * 900,
    "Dragon crossbow": gear("weapon", "The '''dragon crossbow''' requires 64 [[Ranged]] to wield.", arange=94),
    "Twisted bow": gear("2h", "The '''twisted bow''' requires 90 [[Ranged]] to wield.", arange=70, rstr=20),
    "Bandos chestplate": gear("body", "The '''Bandos chestplate''' requires 65 [[Defence]].", str=4, dstab=98, prayer=1),
    "Black d'hide body": gear("body", "The '''body''' requires 70 [[Ranged]] and 40 [[Defence]].", arange=30),
    "Monkey Madness II": "'''Monkey Madness II''' is a quest.",
    "Money making guide/Killing Vorkath": """{{Mmgtable
|Activity = Killing [[Vorkath]]
|Skill = * {{SCP|Ranged|80+}}, {{SCP|Defence|80}} recommended
|Quest = [[Dragon Slayer II]]
|isperkill = y|kph = 20|Category = Combat/High|Intensity = High
|Input1 = Prayer potion(4)|Input1num = 0.5|Input2 = {{Cheap food}}|Input2num = 5
{{#vardefine:roll|{{#expr:1/2}}}}
|Output1 = Dragon bones|Output1num = {{#expr:4*{{#var:roll}}}}
|Output2 = Coins|Output2num = 1000
}}""",
    "Money making guide/Killing a wolf": "{{Mmgtable|Activity = Killing wolves|Skill = {{SCP|Slayer|95}} required|Category = Combat/Low|kph=1|Output1 = Dragon bones|Output1num = 9}}",
    "Money making guide/Killing apes": "{{Mmgtable|Activity = Killing apes|Quest = [[Monkey Madness II]]|Category = Combat/Low|kph=1|Output1 = Dragon bones|Output1num = 9}}",
    "Money making guide/Burying": "{{Mmgtable|Activity = Burying|Skill = {{SCP|Prayer|10}}|Category = Skilling|kph=1|Input1 = Prayer potion(4)|Input1num = 1|Output1 = Coins|Output1num = 7000}}",
}
NAMES = [("BCP", "Bandos chestplate"), ("Monkey Madness 2", "Monkey Madness II")]


def wiki(folder: Path) -> Box:
    with sqlite3.connect(folder / "pages.db") as db:
        db.execute("CREATE TABLE pages (id INTEGER PRIMARY KEY, title TEXT, revision INTEGER, changed TEXT, text BLOB)")
        db.execute("CREATE TABLE redirects (name TEXT PRIMARY KEY, title TEXT, heading TEXT)")
        db.executemany("INSERT INTO pages VALUES (?, ?, 1, '', ?)", [(n, t, zlib.compress(text.encode())) for n, (t, text) in enumerate(PAGES.items(), 1)])
        db.executemany("INSERT INTO redirects VALUES (?, ?, NULL)", NAMES)
    db.close()
    build(folder / "pages.db", folder / "search.db")
    return Box(folder / "search.db")


class Script:
    """A model that says what the test wants, and keeps what it was asked."""

    def __init__(self, *plans: object, reply: str = "Use the **Dragon crossbow** for Vorkath.") -> None:
        self.plans, self.reply, self.seen, self.last = list(plans), reply, [], []

    async def plan(self, messages, form):
        self.seen.append([dict(m) for m in messages])
        plan = self.plans.pop(0) if self.plans else []
        return plan if isinstance(plan, str) else json.dumps({"meaning": "clear question", "lookups": plan})

    async def answer(self, messages):
        self.last = [dict(m) for m in messages]
        return self.reply


async def no_kills() -> str:
    return "Vorkath: 2 (beginner)"


class AssistantTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.box = wiki(self.folder)
        self.addCleanup(lambda: self.box.search and self.box.search.close())
        self.player = Player("Tester One", PLAYER, NOW - 600, lambda: NOW)
        self.tools = Tools(self.box.fresh(), self.player, Prices(self.folder), no_kills)

    async def ask(self, model, question="vorkatn setup, non-melee", history=()):
        return [event async for event in ask(model, self.tools, self.player, question, list(history))]

    async def test_it_looks_up_then_looks_again_then_answers(self):
        read = {"tool": "read_page", "page": "Vorkath/Strategies", "about": "equipment"}
        model = Script([read, {"tool": "my_gear", "style": "ranged"}], [{"tool": "search_wiki", "query": "vorkath"}], [])
        events = await self.ask(model)
        self.assertEqual([e["step"] for e in events if "step" in e],
                         ["Reading: Vorkath/Strategies", "Looking at your ranged gear", "Searching the wiki: vorkath", "Writing the answer"])
        self.assertEqual(events[-1]["answer"], "Use the **Dragon crossbow** for Vorkath.")
        self.assertIn({"title": "Vorkath/Strategies", "link": "https://oldschool.runescape.wiki/w/Vorkath/Strategies"}, events[-1]["sources"])
        first, results = model.seen[0][-1]["content"], model.seen[1][-1]["content"]
        self.assertIn("vorkatn setup, non-melee", first)
        self.assertIn("Ranged 85", first)
        self.assertIn("ruby bolts", results)
        self.assertIn("weapon: Dragon crossbow (ranged +94)", results)
        roles = [m["role"] for m in model.last]
        self.assertEqual(roles, ["system"] + ["user", "assistant"] * (len(roles) // 2 - 1) + ["user"])

    async def test_it_stops_if_the_model_repeats_itself_or_never_ends(self):
        same = {"tool": "my_items", "names": "shark"}
        model = Script([same], [same], [same])
        await self.ask(model)
        self.assertEqual(len(model.seen), 2)
        model = Script(*[[{"tool": "search_wiki", "query": f"vorkath {n}"}] for n in range(9)])
        events = await self.ask(model)
        self.assertEqual(len(model.seen), 3)
        self.assertIn("Now write the answer", model.last[-1]["content"])
        self.assertIn("answer", events[-1])

    async def test_damaged_plans_and_broken_lookups_still_give_an_answer(self):
        self.assertIn("answer", (await self.ask(Script('{"meaning": "cut of')))[-1])
        self.tools.search.gear = None  # a lookup that fails
        model = Script([{"tool": "my_gear", "style": "ranged"}])
        self.assertIn("answer", (await self.ask(model))[-1])
        self.assertIn("did not work", model.last[-3]["content"])

    async def test_all_results_fit_in_the_memory_of_the_model(self):
        calls = [[{"tool": "read_page", "page": "Vorkath/Strategies", "about": f"walk {n}{m}"} for m in range(4)] for n in range(3)]
        model = Script(*calls)
        await self.ask(model, history=[("q" * 1000, "a" * 2000)] * 3)
        size = sum(len(m["content"]) for m in model.last)
        self.assertLess(size, 40_000)
        self.assertLessEqual(len(await self.tools.run(calls[0][0])), MAX_RESULT + 1500)

    async def test_what_the_player_has(self):
        run = self.tools.run
        self.assertIn("bcp: Bandos chestplate x1 (bank)", await run({"tool": "my_items", "names": "bcp, sharks, twisted bow"}))
        self.assertIn("twisted bow: the player does not have it", await run({"tool": "my_items", "names": "bcp, sharks, twisted bow"}))
        self.assertIn("Ranger boots x1 (32.0m)", await run({"tool": "my_items", "names": ""}))
        gear = await run({"tool": "my_gear", "style": "ranged"})
        self.assertIn("body: Black d'hide body (ranged +30)", gear)
        self.assertNotIn("Bandos chestplate (only", gear)
        self.assertEqual(await run({"tool": "my_progress", "about": "quests", "words": "monkey madness 2"}), "Monkey Madness II: not started")
        low = Player("Low", {**PLAYER, "skills": {"Ranged": {"level": 50}}}, NOW, lambda: NOW)
        self.assertIn("CANNOT WEAR YET: needs 64 Ranged", low.gear("ranged", self.tools.search.gear))

    async def test_the_effect_of_the_account_type_is_clear(self):
        card = Player("Ex", SAMPLE, NOW - 7200, lambda: NOW).card()
        self.assertIn("cannot use the Grand Exchange", card)
        self.assertIn("2 hours old", card)
        self.assertIn("Morytania hard", card)
        self.assertLess(len(card), 1200)
        empty = Player("New", {}, NOW, lambda: NOW)
        self.assertIn("must open it", empty.card())
        for about in ("quests", "diaries", "combat achievements", "slayer"):
            self.assertIn("not known", empty.progress(about, ""))

    async def test_without_an_account(self):
        tools = Tools(self.box.fresh(), None, Prices(self.folder), no_kills)
        self.assertIn("/register", await tools.run({"tool": "my_gear", "style": "melee"}))
        model = Script([])
        events = [e async for e in ask(model, tools, None, "hi", [])]
        self.assertIn("no account is linked", model.last[1]["content"])
        self.assertIn("answer", events[-1])

    def test_prices(self):
        prices = Prices(self.folder)
        self.assertIn("no prices yet", prices.text(["whip"]))
        for name in ("latest/2026-12-31", "items"):
            (self.folder / name).mkdir(parents=True)
        (self.folder / "items/2026-12-31.json").write_text(json.dumps([{"id": 1, "name": "Dragon bones", "limit": 7500}, {"id": 2, "name": "Black d'hide body", "limit": 70}]))
        duckdb.sql("SELECT 1 AS item, 2500 AS high, 0 AS highTime, 2450 AS low, 0 AS lowTime").write_parquet(str(self.folder / "latest/2026-12-31/2026-12-31T10.parquet"))
        self.assertEqual(prices.text(["dragon bones"]), "Dragon bones: buy now for 2,500, sell now for 2,450, buy limit 7,500")
        self.assertIn("not on the Grand Exchange", prices.text(["Fire cape"]))
        self.assertIn("not on the Grand Exchange", prices.text(["black dhide body"]))  # known item, but no price

    async def test_money_makers_fit_the_player(self):
        self.tools.prices.items = {"dragon bones": (1, "Dragon bones", None), "prayer potion(4)": (2, "Prayer potion(4)", None)}
        self.tools.prices.rows = {1: (2600, 2500), 2: (10_000, 9_000)}
        self.tools.prices._load = lambda: True
        text = await self.tools.run({"tool": "money_makers", "kind": "any"})
        # 20 kills: 40 bones for 2,450 after tax, 20,000 coins, minus 10 potions for 10,000.
        self.assertIn("Killing Vorkath [Combat/High, effort High]: about 18.0k for one hour (supplies cost 100.0k; recommended: 80 Defence)", text)
        self.assertNotIn("wolves", text)  # 95 Slayer
        self.assertNotIn("apes", text)  # the quest is not finished
        self.assertNotIn("Burying", text)  # costs more than it gives
        self.assertIn("Money making guide/Killing Vorkath", self.tools.pages)
        self.tools.player = Player("Ex", SAMPLE, NOW, lambda: NOW)
        self.assertIn("NOT real for him", await self.tools.run({"tool": "money_makers", "kind": "combat"}))

    def test_the_model_sees_each_lookup_that_it_can_use(self):
        for form in FORMS:
            self.assertIn(form["properties"]["tool"]["const"] + " {", GUIDE)

    async def test_conversation_and_web_server(self):
        accounts = type("Fake", (), {"player": lambda _, d: self._player(d), "kills": lambda _, d: no_kills()})()
        clock = [NOW]
        model = Script([{"tool": "my_kills"}])
        assistant = Assistant(model, self.box, Prices(self.folder), accounts, lambda: clock[0])
        async with TestClient(TestServer(app(assistant))) as client:
            async def send(question, who="1"):
                answer = await client.post("/ask", json={"discord": who, "question": question})
                return [json.loads(line) for line in (await answer.text()).splitlines()]

            lines = await send("best setup for vorkath")
            self.assertEqual([next(iter(line)) for line in lines], ["step", "step", "answer"])
            await send("and what about the cheap version?")
            self.assertEqual(model.last[1]["content"], "best setup for vorkath")
            self.assertEqual(model.last[2]["content"], model.reply)
            await send("hello", who="2")
            self.assertNotIn("best setup for vorkath", json.dumps(model.last))
            await client.post("/forget", json={"discord": "1"})
            await send("new")
            self.assertNotIn("best setup for vorkath", json.dumps(model.last))
            clock[0] += 16 * 60
            await send("later")
            self.assertEqual(len(model.last), 4)  # system, question, plan, answer now: no old conversation
            self.assertEqual(list(assistant.memory), ["1"])

            async def broken(messages, form):
                raise ModelProblem("The language model does not answer.")
            model.plan = broken
            self.assertEqual((await send("x"))[-1], {"error": "The language model does not answer."})
            self.assertFalse(assistant.turn.locked())

    async def _player(self, discord):
        return self.player if discord == "1" else None

    async def test_the_model_server(self):
        bodies, state = [], {"code": 200}

        async def chat(request):
            bodies.append(await request.json())
            return web.json_response({"choices": [{"message": {"content": "<think>x</think>Hello<end_of_turn>"}}]}, status=state["code"])

        server = web.Application()
        server.add_routes([web.post("/v1/chat/completions", chat)])
        async with TestServer(server) as running:
            model = LlamaServer(str(running.make_url("")))
            self.assertEqual(await model.answer([]), "Hello")
            await model.plan([], {"type": "object"})
            self.assertEqual(bodies[1]["response_format"]["json_schema"]["schema"], {"type": "object"})
            for code, text in ((503, "still starting"), (400, "shorter")):
                state["code"] = code
                with self.assertRaisesRegex(ModelProblem, text):
                    await model.answer([])
        with self.assertRaisesRegex(ModelProblem, "does not answer"):
            await model.answer([])
