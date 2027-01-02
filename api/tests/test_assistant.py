"""The model is a script here. How a real model answers is measured on the server: assistant-check."""

import json
import re
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import duckdb
import sqlite3
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from assistant.agent import ask, sources
from assistant.bosses import difficulty
from assistant import check, compare, player_questions
from assistant.damage import BOSS, EASY, damage, weapons
from assistant.language import language
from assistant.marks import mark
from assistant.model import LlamaServer, ModelProblem
from assistant.player import Player
from assistant.prices import Prices
from assistant.tools import FORMS, GUIDE, MAX_RESULT, Tools
from assistant.web import Assistant, app
from search.index import build
from search.query import Box

NOW = 1_798_700_000
PLAYER = {**check.PLAYER, "quests": {"finished": 2, "total": 4, "questPoints": 150, "entries": [
    {"name": "Dragon Slayer II", "state": "FINISHED"}, {"name": "The Grand Tree", "state": "FINISHED"}, {"name": "Monkey Madness I", "state": "NOT_STARTED"},
    {"name": "Monkey Madness II", "state": "NOT_STARTED"}, {"name": "King's Ransom", "state": "NOT_STARTED"}, {"name": "Recipe for Disaster - Evil Dave", "state": "IN_PROGRESS"}]}}
SAMPLE = json.loads((Path(__file__).parents[2] / "tests/samples/account-example.json").read_text("utf-8"))


def gear(slot: str, text: str, **bonuses: int) -> str:
    return f"{text}\n{{{{Infobox Bonuses|slot = {slot}|{'|'.join(f'{k} = {v}' for k, v in bonuses.items())}}}}}"


PAGES = {
    "Slimy demon": "{{Infobox Monster|name = Slimy demon|slaylvl = 85|hitpoints = 150|def1 = 60|dslash = 10}}\nA demon.\n==Drops==\n{{DropsLine|name=Twisted bow|quantity=1|rarity=1/512|raritynotes={{NamedRef|{{x}}}}}}",
    "Vorkath": "'''Vorkath''' is a dragon with 750 hitpoints.",
    "Vorkath/Strategies": "==Equipment==\nUse a crossbow with ruby bolts.\n==The fight==\nWalk from the acid. " + "Walk again. " * 900,
    "Dragon crossbow": gear("weapon", "The '''dragon crossbow''' requires 64 [[Ranged]] to wield.", arange=94),
    "Twisted bow": gear("2h", "The '''twisted bow''' requires 80 [[Ranged]] to wield.", arange=70, rstr=20, speed=5).replace("}}", "|combatstyle = Bow}}"),
    "Abyssal whip": gear("weapon", "The '''whip''' requires 70 [[Attack]].", aslash=82, str=82, speed=4).replace("}}", "|combatstyle = Whip}}"),
    "Steel whip": gear("weapon", "The '''whip''' requires 70 [[Attack]].", aslash=99, str=99, speed=4).replace("}}", "|combatstyle = Whip}}"),
    "Ape sword": gear("weapon", "The '''sword''' can only be wielded by players who completed [[Monkey Madness I]].", aslash=120, str=120, speed=4).replace("}}", "|combatstyle = Slash Sword}}"),
    "Crystal helm": gear("head", "The '''crystal helm''' gives a 5% accuracy bonus when using the [[crystal bow]]. It requires 70 [[Defence]].", arange=9, prayer=2),
    "Ape gloves": gear("hands", "'''Ape gloves''' are sold after completing the entire [[Monkey Madness II]] quest.", str=12),
    "Pure": "'''Pure''' may refer to:\n* [[Combat pure]], a player with low defence\n* [[Lemon]], a fruit",
    "Combat pure": "A '''combat pure''' keeps a low [[Defence]] level.",
    "Ape Diary": "The '''Ape Diary''' is a diary.\n==Overview==\n<tabber>\n|-|\nEasy=\n{{DiarySkillStats\n|maxrefs=2\n|Thieving = 5\n|Total = 36\n}}\n{|\n! Quest requirements\n|-\n|[[The Grand Tree]]\n|}\n|-|\nHard=\n{{DiarySkillStats\n|Agility = 90\n|Prayer = 42\n|Total = 400\n}}\n{|\n! Quest requirements\n|-\n|[[The Grand Tree]]\n|-\n|[[Monkey Madness II]]\n|}\n{|\n! Additional requirements\n|-\n|Started [[Monkey Madness I]]\n|}\n</tabber>",
    "Money making guide/Resting": "{{Mmgtable|Activity = Resting|Category = Skilling|Intensity = Low|kph=1|Output1 = Coins|Output1num = 500}}",
    "Bandos chestplate": gear("body", "The '''Bandos chestplate''' requires 65 [[Defence]].", str=4, dstab=98, prayer=1),
    "Black d'hide body": gear("body", "The '''body''' requires 70 [[Ranged]] and 40 [[Defence]].", arange=30),
    "Monkey Madness II": """{{Infobox Quest|name = Monkey Madness II}}
{{Quest details
|start = Talk to [[King Narnode Shareen]].
|difficulty = Grandmaster|length = Very Long
|requirements = * Completion of the following quests:
** [[Monkey Madness I]]
*** [[The Grand Tree]]
** [[Recipe for Disaster/Freeing Evil Dave|Recipe for Disaster]] (Freeing [[Evil Dave]])
*{{SCP|Slayer|69|link=yes}} {{Boostable|no}} {{Questreqstart|yes}}
*{{SCP|Crafting|70|link=yes}} {{Boostable|yes}}
*{{SCP|Agility|15}} (47 is recommended)
*{{SCP|Magic|99}} or a [[light source]]
*100 [[Kudos]]
|items = *A [[pickaxe]] (any)
*An [[axe]]
*All [[tools]]
**[[Rope]]
*30 [[Lemon]]s
*500 [[Shark]]s
*A [[Twisted bow|bow]]/[[Dragon crossbow]]
*[[Spade]], [[Lemon]]
*[[Rope]] (obtainable during the quest)
*[[Grapes]] (obtainable during the quest)
*[[Food]]
|kills = *[[Kruk]] (level 207)
}}""",
    "Monkey Madness II/Quick guide": "{{Infobox Quest|name = x}}\n==Details==\n* Start at the tree\n==Walkthrough==\n===The tree===\n* Talk to Narnode. {{Chat option|1 Yes.}}\n* Talk to [[Garkor]] with the lemon. {{Chat option|1 Hello.|2 Yes, I do.|2 Bye.}}\n* Quiz answers:\n** Red\n** Blue"
                                     "\n===The lab===\nItems required: a [[lemon]]\n* Plant the marigolds (takes 20 minutes).\n* Kill [[Kruk]].\n* Take the old key.\n===The tower===\n* Climb up the old tower.\n==Rewards==\n* 4 quest points",
    "Monkey Madness I": "{{Infobox Quest|name = x}}\n{{Quest details|start = Talk.|difficulty = Master|length = Long|requirements = * Completion of [[The Grand Tree]]}}",
    "The Grand Tree": "{{Infobox Quest|name = x}}\n{{Quest details|start = Talk.|difficulty = Experienced|length = Long}}",
    "Recipe for Disaster/Freeing Evil Dave": "{{Infobox Quest|name = x}}\n{{Quest details|start = Talk.|difficulty = Special|length = Short|requirements = {{SCP|Cooking|25}} {{Boostable|yes}}}}",
    **{name: "{{Infobox Item|name = x}}" for name in ("Lemon", "Shark", "Rope", "Spade", "Grapes", "Uncut dragonstone")},
    "Salve amulet(ei)": gear("neck", "The '''Salve amulet(ei)''' gives a 20% increase in accuracy and damage against [[undead]] monsters.<ref>10% x</ref>", prayer=3),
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
NAMES = [("Tbow", "Twisted bow"), ("BCP", "Bandos chestplate"), ("Monkey Madness 2", "Monkey Madness II")]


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
        yield self.reply[:3]
        yield self.reply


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
        self.assertIn("weapon: USE Dragon crossbow (ranged +94)", results)
        self.assertIn({"text": "Use"}, events)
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
        self.assertIn("body: USE Black d'hide body (ranged +30)", gear)
        self.assertNotIn("Bandos chestplate (only", gear)
        self.assertIn("better ONLY against undead monsters. The Salve amulet(ei) gives a 20% increase in accuracy and damage against undead monsters.", gear)
        self.assertRegex(gear, r"Prayers for ranged, best first: Deadeye \(only .*; Eagle Eye\. ")
        self.assertIn("Extended super antifire(4) x12", gear)
        self.assertNotIn("Piety", self.player.prayer("melee"))  # King's Ransom is not finished
        self.assertEqual(await run({"tool": "my_progress", "about": "quests", "words": "monkey madness 2"}), "Monkey Madness II: not started")
        low = Player("Low", {**PLAYER, "skills": {"Ranged": {"level": 50}}}, NOW, lambda: NOW)
        self.assertIn("CANNOT WEAR YET: needs 64 Ranged", low.gear("ranged", self.tools.search.gear))

    async def test_a_quest_compared_with_the_player(self):
        text = await self.tools.run({"tool": "quest_check", "quest": "monkey madness 2"})
        self.assertIn("too LOW: 69 Slayer (player has 62).", text)
        self.assertIn("high enough: 70 Crafting, 15 Agility.", text)
        self.assertIn("NOT finished, in this order: Monkey Madness I; Recipe for Disaster - Evil Dave.", text)
        self.assertIn("not checked: 99 Magic or a light source; 100 Kudos.", text)
        self.assertIn("that the player HAS: A pickaxe (any); Rope; A bow/Dragon crossbow; Rope (obtainable during the quest)\n", text)
        self.assertIn("still GET: 30 Lemons; 500 Sharks [has only 400]\n", text)
        self.assertIn("gets during the quest: Grapes", text)
        self.assertIn("CHECK this himself: An axe; Spade, Lemon; Food\n", text)  # a pickaxe is not an axe
        self.assertIn("can NOT finish", text)
        self.assertIn("First quest to do: Monkey Madness I. Start: Talk.", text)
        self.assertEqual(self.tools.read, ["Monkey Madness II"])
        self.assertIn("State for this player: finished", await self.tools.run({"tool": "quest_check", "quest": "The Grand Tree"}))
        self.assertIn("no quest", await self.tools.run({"tool": "quest_check", "quest": "the grumblor war"}))
        ready = await self.tools.run({"tool": "next_quests"})
        self.assertIn("not finished:\n- Recipe for Disaster - Evil Dave (", ready)
        self.assertIn("quests first:\n- Monkey Madness I (difficulty Master; length long; 0 quest points; necessary for Monkey Madness II)", ready)
        lower = {**PLAYER, "skills": {**PLAYER["skills"], "Cooking": {"level": 23}}}
        boost = Tools(self.box.fresh(), Player("B", {**lower, "quests": {"entries": [{"name": "Recipe for Disaster - Evil Dave", "state": "NOT_STARTED"}]}}, NOW), Prices(self.folder), no_kills)
        self.assertIn("boost (at most 3 levels):\n- Recipe for Disaster - Evil Dave", await boost.run({"tool": "next_quests"}))
        nobody = Tools(self.box.fresh(), None, Prices(self.folder), no_kills)
        self.assertIn("Levels: 69 Slayer", await nobody.run({"tool": "quest_check", "quest": "Monkey Madness II"}))

    async def test_a_finished_quest_still_shows_its_items(self):
        done = {**PLAYER, "quests": {"entries": [{"name": "Monkey Madness II", "state": "FINISHED"}]}}
        text = await Tools(self.box.fresh(), Player("X", done, NOW, lambda: NOW), Prices(self.folder), no_kills).run({"tool": "quest_check", "quest": "mm2 monkey madness 2"[4:]})
        self.assertIn("State for this player: finished", text)
        self.assertIn("different account", text)
        self.assertIn("must still GET: 30 Lemons", text)
        self.assertNotIn("too LOW", text)

    async def test_an_item_that_the_model_forgets_comes_back(self):
        check = [{"tool": "quest_check", "quest": "Monkey Madness II"}]
        reply = (await self.ask(Script(check, reply="**You have:** a pickaxe, rope\n**Still to get:**\n- 500 sharks\n- lemons")))[-1]["answer"]
        self.assertTrue(reply.endswith("lemons\n\n**You also have:** Dragon crossbow"), reply)
        self.tools = Tools(self.box.fresh(), self.player, Prices(self.folder), no_kills)
        reply = (await self.ask(Script(check, reply="No, you need 69 Slayer first.")))[-1]["answer"]
        self.assertEqual(reply, "No, you need 69 Slayer first.")

    async def test_the_steps_of_a_quest_from_the_place_of_the_player(self):
        async def steps(last, state="IN_PROGRESS", places=None):
            data = {**PLAYER, "quests": {"entries": [{"name": "Monkey Madness II", "state": state}]}}
            tools = Tools(self.box.fresh(), Player("X", data, NOW - 7200, lambda: NOW), Prices(self.folder), no_kills)
            tools.places = places or {}
            text = await tools.run({"tool": "quest_steps", "quest": "monkey madness 2", "last": last})
            return text, {**tools.places, **tools.given}

        first, places = await steps("", "NOT_STARTED")
        self.assertIn('[The tree]\n- Talk to Narnode. (talk options: "1 Yes.")\n- Talk to Garkor with the lemon. (talk options in this order: 1, 2, 2. The first one is "Hello.")\n'
                      "- Quiz answers:\n  - Red\n  - Blue\nSections after this: The lab; The tower\n", first)
        self.assertNotIn("Start at the tree", first)
        self.assertRegex(first, r"does NOT have in his data: 30 Lemons; 500 Sharks.* 2 hours old")
        quiz, _ = await steps("i talked to garkor", places=places)
        self.assertIn("other steps:\n[The tree]\n- Quiz answers:\n  - Red", quiz)
        for done in ("ive done the quiz what now?", "done", "ok what now", "i talked to garkor and did the quiz"):
            text, after = await steps(done, places=places)
            self.assertIn("other steps:\n[The lab]\n- BRING for this part: a lemon\n- Plant the marigolds (takes 20 minutes).", text, done)
            self.assertIn("His data does not have: Lemon.", text)
            self.assertIn("Something here takes 20 minutes", text)
            self.assertNotIn("30 Lemons", text)
        wait, tower = await steps("what can i do while the marigolds grow", places=after)
        self.assertIn("waits for this: Plant the marigolds", wait)
        self.assertIn("[The tower]\n- Climb up the old tower.\n", wait)
        self.assertIn('the rest of "The lab"', wait)
        self.assertIn("That was the last step", (await steps("done", places=tower))[0])
        stuck, same = await steps("i cant find garkor", places=places)
        self.assertIn("PROBLEM with this step, it is not done yet: [The tree] Talk to Garkor", stuck)
        self.assertEqual(same, places)
        # Without steps from before:
        unknown, _ = await steps("")
        self.assertIn("ASK him what he did last", unknown)
        self.assertIn("The tree; The lab; The tower", unknown)
        self.assertIn("did this: Plant the marigolds", (await steps("i planted the marigolds"))[0])
        self.assertIn('No step fits "banana"', (await steps("banana"))[0])

    async def test_the_place_in_a_quest_stays_longer_than_the_conversation(self):
        accounts = type("Fake", (), {"player": lambda _, d: self._player(d), "kills": lambda _, d: no_kills()})()
        clock = [NOW]
        look = [{"tool": "quest_steps", "quest": "Monkey Madness II", "last": ""}]
        model = Script()
        assistant = Assistant(model, self.box, Prices(self.folder), accounts, lambda: clock[0])

        async def say(question):
            # The model asks two times in one question: the player must still get the next part only.
            model.plans = [look, [{"tool": "quest_steps", "quest": "monkey madness 2", "last": "done"}], []]
            async for _ in assistant.answer("1", question):
                pass
            return json.dumps(model.last)

        await say("how do i start mm2")
        clock[0] += 5 * 3600
        later = await say("what now")
        self.assertNotIn("how do i start mm2", later)
        self.assertIn("does this quest now, with your steps: Monkey Madness II", later)
        self.assertIn("Plant the marigolds", later)
        assistant.forget("1")
        self.assertNotIn("does this quest now", await say("hello"))

    async def test_items_from_a_free_to_play_world(self):
        bank = {"loaded": True, "items": [check.item("Lemon (Members)", 20), check.item("Lemon", 10), check.item("Salve amulet(ei) (Members)"), check.item("Twisted bow (Members)")]}
        player = Player("F", {**PLAYER, "bank": bank}, NOW, lambda: NOW)
        self.assertEqual(player.items()["Lemon"]["quantity"], 30)
        tools = Tools(self.box.fresh(), player, Prices(self.folder), no_kills)
        text = await tools.run({"tool": "quest_check", "quest": "Monkey Madness II"})
        self.assertIn("30 Lemons", text.split("still GET")[0])
        self.assertIn("Salve amulet(ei) (neck): better ONLY against undead monsters", await tools.run({"tool": "my_gear", "style": "ranged"}))

    def test_the_comparison_does_not_say_which_model_is_which(self):
        questions = [q for _, _, talk in compare.QUESTIONS for q in talk]
        self.assertEqual(len(questions), 40)
        for _, must, wrong in questions:
            re.compile(must), re.compile(wrong)
        result = check.Result("how much is it", False, "7", "It is 7.", good=True, first_word=1, seconds=2, plans=[(1, "x", [{"tool": "prices", "names": "y"}])], numbers=["y: 7"])
        text = compare.write(self.folder, {"Model 1": [("fact", "normal", result)], "Model 2": [("fact", "normal", result)]}).read_text()
        self.assertEqual(text.count("ok: It is 7."), 2)
        self.assertIn("PRICES: y: 7", text)
        self.assertNotRegex(text.lower(), "gemma|qwen")

    def test_sources_know_whole_names(self):
        pages = {"Dragon Slayer I": "1", "Dragon Slayer II": "2"}
        self.assertEqual([s["title"] for s in sources(pages, list(pages), "You finished **Dragon Slayer II**.")], ["Dragon Slayer II"])

    async def test_marks_show_what_the_player_does_not_have(self):
        def marked(text):
            return mark(text, self.player, self.tools.quests)

        self.assertEqual(marked("With 84 Magic and 70 Prayer"), "With 84 Magic [TOO HIGH: the player has 80] and 70 Prayer")
        self.assertEqual(marked("needs Magic level of 84."), "needs Magic level of 84 [TOO HIGH: the player has 80].")
        self.assertEqual(marked("Complete Monkey Madness II."), "Complete Monkey Madness II [quest NOT finished by the player].")
        for same in ("+99 Magic", "99 Magic damage", "restores 99 Prayer points", "Dragon Slayer II", "1,599 Magic", "Magic 84%", "Slayer 1995"):
            self.assertEqual(marked(same), same)
        self.assertEqual(mark("99 Magic", None, None), "99 Magic")
        page = await self.tools.run({"tool": "read_page", "page": "Monkey Madness II", "about": "requirements"})
        self.assertIn("69 [TOO HIGH: the player has 62]", page)

    async def test_nicknames_and_what_the_player_cannot_kill(self):
        model = Script([{"tool": "read_page", "page": "tbow", "about": "where to get it"}])
        await self.ask(model, "where do i get a tbow")
        self.assertIn("Names in the message, from the wiki: tbow = Twisted bow\n", model.last[1]["content"])
        self.assertIn("dropped by Slimy demon (needs 85 Slayer [TOO HIGH: the player has 62]) (quantity 1, chance 1/512)", model.last[3]["content"])
        for question in ("what do i need for monkey madness 2", "where do i get a grumblor sword", "i got 99 mining what now"):
            self.assertEqual(self.tools.meant(question), {}, question)
        page = await self.tools.run({"tool": "read_page", "page": "Dragon crossbow", "about": "stats"})
        self.assertIn("[The player HAS this already: Dragon crossbow x1]", page)

    async def test_upgrades_fit_the_money_and_the_levels(self):
        cost = {"Salve amulet(ei)": 1, "Bandos chestplate": 9_000_000, "Twisted bow": 5}
        self.tools.prices.exact = lambda name: (cost[name],) * 2 if name in cost else None
        poor = {**PLAYER, "bank": {"loaded": True, "items": [check.item("Coins", 9_500_000), check.item("Black d'hide body")]}}
        self.tools.player = Player("P", poor, NOW, lambda: NOW)
        text = await self.tools.run({"tool": "upgrades", "style": "melee"})
        self.assertIn("body: Bandos chestplate (+4 strength, +1 prayer, SMALL gain) price 9.0m coins, then he has 500.0k left, instead of Black d'hide body", text)
        cost["Bandos chestplate"] = 10_000_000
        self.assertNotIn("Bandos", await self.tools.run({"tool": "upgrades", "style": "melee"}))
        self.assertNotIn("Twisted bow", await self.tools.run({"tool": "upgrades", "style": "ranged"}))
        self.tools.player = Player("I", {**poor, "accountTypeName": "ironman"}, NOW, lambda: NOW)
        self.assertIn("cannot buy gear", await self.tools.run({"tool": "upgrades", "style": "melee"}))

    def test_the_damage_of_a_weapon(self):
        zero = dict.fromkeys(("astab", "aslash", "acrush", "amagic", "arange", "dstab", "dslash", "dcrush", "dmagic", "drange", "str", "rstr", "mdmg", "prayer"), 0) | {"needs": {}, "effect": ""}
        whip = {**zero, "slot": "weapon", "aslash": 82, "str": 82, "speed": 4, "kind": "whip"}
        nobody = Player("N", {"skills": {s: {"level": 99} for s in ("Attack", "Strength", "Ranged", "Magic")}}, NOW, lambda: NOW)
        # By hand: max hit 25, roll 107 * 146 against 79 * 79, 0.8002 * 12.5 / 2.4 seconds.
        self.assertAlmostEqual(damage("Abyssal whip", whip, "melee", nobody, {}, EASY, (1.0, 1.0))[0], 4.168, places=2)
        lance = {**zero, "slot": "weapon", "astab": 85, "str": 70, "speed": 4, "kind": "spear"}
        dragon = {**EASY, "kinds": ["dragon"]}
        self.assertGreater(damage("Dragon hunter lance", lance, "melee", nobody, {}, dragon, (1.0, 1.0))[0], 1.2 * damage("Dragon hunter lance", lance, "melee", nobody, {}, EASY, (1.0, 1.0))[0])
        bow = {**zero, "slot": "2h", "arange": 70, "rstr": 20, "speed": 5, "kind": "bow"}
        mage = {**BOSS, "mage": 250}
        self.assertGreater(damage("Twisted bow", bow, "ranged", nobody, {}, mage, (1.0, 1.0))[0], 2 * damage("Twisted bow", bow, "ranged", nobody, {}, {**BOSS, "mage": 50}, (1.0, 1.0))[0])
        staff = {**zero, "slot": "2h", "amagic": 35, "speed": 5, "kind": "powered staff"}
        self.assertEqual(damage("Tumeken's shadow", staff, "magic", nobody, {}, EASY, (1.0, 1.0))[1], "magic")
        self.assertIsNone(damage("Trident of the seas", staff, "ranged", nobody, {}, EASY, (1.0, 1.0)))
        self.assertIsNone(damage("Staff of fire", {**staff, "kind": "staff"}, "magic", nobody, {}, EASY, (1.0, 1.0)))

    async def test_which_weapon_to_buy(self):
        cost = {"Twisted bow": 1_500_000_000, "Steel whip": 1_000_000, "Ape sword": 5_000}
        self.tools.prices.exact = lambda name: (cost[name],) * 2 if name in cost else None
        call = {"tool": "weapons", "style": "melee", "against": "slimy demon", "names": "whip or ape sword"}
        text = await self.tools.run(call)
        self.assertIn("against Slimy demon.", text)
        self.assertRegex(text, r"- Steel whip \(slash\): [\d.]+: \+\d+%; price 1.0m coins, then he has 8.5m left")
        self.assertNotIn("- Ape sword", text)  # needs a quest
        self.assertRegex(text, r"ASKED: Ape sword .*CANNOT USE YET: needs Monkey Madness I\)")
        self.assertIn('"grumblor" is not known. General numbers', await self.tools.run({**call, "against": "grumblor"}))
        self.assertRegex(await self.tools.run({**call, "style": "ranged", "against": ""}), r"Goals to save for:\n- Twisted bow .*TOO EXPENSIVE now|ASKED")
        self.tools.player = Player("I", {**PLAYER, "accountTypeName": "ironman"}, NOW, lambda: NOW)
        text = await self.tools.run(call)
        self.assertIn("he cannot buy these", text)
        self.assertIn("He must GET them himself", text)

    def test_weapons_for_a_few_more_levels(self):
        zero = dict.fromkeys(("astab", "aslash", "acrush", "amagic", "arange", "dstab", "dslash", "dcrush", "dmagic", "drange", "str", "rstr", "mdmg", "prayer"), 0) | {"effect": "", "slot": "weapon", "speed": 4, "kind": "slash sword"}
        everything = {"Old sword": {**zero, "aslash": 50, "str": 50, "needs": {"Attack": 40}}, "Soon sword": {**zero, "aslash": 90, "str": 90, "needs": {"Attack": 64}},
                      "Far sword": {**zero, "aslash": 99, "str": 99, "needs": {"Attack": 80}}, "Mystery sword": {**zero, "aslash": 99, "str": 99, "needs": {}}}
        data = {"skills": {s: {"level": 60} for s in ("Attack", "Strength", "Prayer")}, "bank": {"items": [{"name": "Old sword", "quantity": 1}, {"name": "Coins", "quantity": 500}]}}
        text = weapons("melee", Player("N", data, NOW, lambda: NOW), everything, everything.get, lambda name: (1000, 1000), None)
        self.assertRegex(text, r"needs a few more levels first:\n- Soon sword .*TOO EXPENSIVE now; needs 64 Attack \(he has 60\)")
        self.assertNotIn("Far sword", text)
        self.assertNotIn("Mystery sword", text)  # the wiki does not tell its level

    async def test_a_diary_is_compared_with_the_player(self):
        text = await self.tools.run({"tool": "quest_check", "quest": "Hard Ape Diary"})
        self.assertIn("too LOW: 90 Agility (player has 60)\n", text)
        self.assertIn("high enough: 42 Prayer", text)
        self.assertRegex(text, r"NOT finished: Monkey Madness II[^;]*\[needs")
        self.assertIn("Quests that are finished: The Grand Tree", text)
        self.assertIn("Started Monkey Madness I (NOT finished)", text)
        self.assertNotIn("Easy level", text)
        self.assertIn("Easy level", await self.tools.run({"tool": "quest_check", "quest": "ape diary"}))
        self.assertIn("There is no diary", await self.tools.run({"tool": "quest_check", "quest": "moon diary"}))

    async def test_all_quests_before_an_item(self):
        """It said that Barrows gloves do not need Desert Treasure, because their page names only the last quest."""
        text = await self.tools.run({"tool": "read_page", "page": "Ape gloves", "about": "requirements"})
        self.assertIn("needs ALL these quests before: The Grand Tree, Monkey Madness I [quest NOT finished by the player], ", text)

    async def test_a_page_with_more_meanings(self):
        text = await self.tools.run({"tool": "read_page", "page": "Pure", "about": ""})
        self.assertIn("keeps a low Defence level", text)
        self.assertNotIn("[Lemon]", text)

    def test_it_calculates_if_the_player_compares_weapons(self):
        read = {"tool": "read_page", "page": "Abyssal whip", "about": "stats"}
        calls = self.tools.complete([read, {"tool": "my_kills"}], "steel whip or my whip for slimy demon? . Compare Steel whip and Abyssal whip against Slimy demon")
        self.assertEqual(calls[1:], [{"tool": "my_kills"}])
        self.assertEqual((calls[0]["tool"], calls[0]["style"], calls[0]["against"]), ("weapons", "melee", "Slimy demon"))
        self.assertEqual(set(calls[0]["names"].split(", ")), {"Steel whip", "Abyssal whip"})
        two = self.tools.complete([], "tbow or steel whip first")
        self.assertEqual({c["style"] for c in two}, {"melee", "ranged"})
        self.assertEqual(self.tools.complete([read], "where does the Abyssal whip drop"), [read])
        self.assertEqual(self.tools.complete([read], "what now"), [read])

    def test_gear_that_helps_only_sometimes(self):
        items = [{"name": n, "quantity": 1} for n in ("Crystal helm", "Salve amulet(ei)", "Black d'hide body")]
        player = Player("T", {**PLAYER, "bank": {"items": items}}, NOW, lambda: NOW)
        ranged, melee = (player.gear(style, self.tools.search.gear) for style in ("ranged", "melee"))
        self.assertIn("EFFECT: The crystal helm", ranged)
        self.assertNotIn("EFFECT: The crystal helm", melee)
        self.assertNotIn("neck: USE", ranged)
        self.assertIn("body: nothing that helps melee. He can wear Black d'hide body", melee)

    async def test_afk_methods(self):
        text = await self.tools.run({"tool": "money_makers", "kind": "afk"})
        self.assertIn("Resting [Skilling, effort Low]", text)
        self.assertNotIn("Vorkath", text)

    async def test_a_far_quest_gives_no_list_of_items(self):
        beginner = Player("B", {**PLAYER, "skills": {k: {"level": 1} for k in PLAYER["skills"]}}, NOW, lambda: NOW)
        tools = Tools(self.box.fresh(), beginner, Prices(self.folder), no_kills)
        self.assertIn("must still GET", await tools.run({"tool": "quest_check", "quest": "Monkey Madness II"}))
        with mock.patch("assistant.quests.FAR", 3):
            tools = Tools(self.box.fresh(), beginner, Prices(self.folder), no_kills)
            text = await tools.run({"tool": "quest_check", "quest": "Monkey Madness II"})
        self.assertIn("He is FAR from this quest", text)
        self.assertNotIn("must still GET", text)
        self.assertEqual(tools.quests.forgotten("30 Lemons, 500 Sharks"), "")

    def test_the_questions_of_players(self):
        for kind, talk in player_questions.QUESTIONS:
            for _, must, wrong in talk:
                re.compile(must), re.compile(wrong)
            data = check.test_data(self.box.fresh(), kind)
            self.assertIn("Levels:", Player("T", data, NOW, lambda: NOW).card())
        self.assertEqual(check.test_data(self.box.fresh(), "ironman")["accountTypeName"], "ironman")

    async def test_armour_that_helps_a_weapon_of_the_player_stays(self):
        stats = {"Crystal body": {"slot": "body", "needs": {}, "arange": 31, "effect": "When equipped, a 7.5% damage bonus is applied to the crystal bow or Bow of Faerdhinen."},
                 "Masori body": {"slot": "body", "needs": {}, "arange": 43, "effect": ""}, "Twisted buckler": {"slot": "shield", "needs": {}, "arange": 18, "effect": ""}, "Bow of Faerdhinen": {"slot": "2h", "needs": {}, "arange": 128, "effect": ""}}
        zero = dict.fromkeys(("rstr", "prayer", "dstab", "dslash", "dcrush", "dmagic", "drange"), 0) | {"effect": ""}
        gear = {name: {**zero, **numbers} for name, numbers in stats.items()}
        items = [check.item("Coins", 80_000_000), check.item("Crystal body")]
        alone = Player("A", {"bank": {"items": items}}, NOW, lambda: NOW).upgrades("ranged", gear, lambda name: (56_000_000, 1))
        self.assertIn("Masori body (+12 ranged accuracy) price 56.0m coins, then he has 24.0m left, instead of Crystal body", alone)
        bow = Player("B", {"bank": {"items": [*items, check.item("Bow of faerdhinen (c)")]}}, NOW, lambda: NOW).upgrades(
            "ranged", gear, lambda name: (56_000_000, 1), stats=lambda name: gear.get(name.replace(" (c)", "").replace("faer", "Faer")))
        self.assertIn("KEEP Crystal body, because he has Bow of faerdhinen (c)", bow)
        self.assertNotIn("Masori", bow)
        self.assertIn("Twisted buckler", alone)
        self.assertNotIn("Twisted buckler", bow)
        self.assertIn("Bow of faerdhinen (c), needs both hands", bow)
        have = Player("B", {"bank": {"items": [check.item("Bow of faerdhinen (c)"), check.item("Twisted buckler")]}}, NOW, lambda: NOW).gear("ranged", lambda name: gear.get(name.replace(" (c)", "").replace("faer", "Faer")))
        self.assertIn("his best ranged weapon is Bow of faerdhinen, so no shield", have)

    async def test_the_answer_has_the_language_of_the_question(self):
        for question, name in (("Where do i get berserker ring?", "English"), ("what should i upgrade first with my money?", "English"), ("why is the tbow so good?", "English"),
                               ("vorkath setup", "English"), ("wie viele hitpoints hat vorkath?", "German"), ("wo bekomme ich einen berserker ring", "German"),
                               ("hvordan får jeg en berserker ring", "Danish or Norwegian"), ("was vorkath hard to make", "English"), ("im doing ds2, what now", "English")):
            self.assertEqual(language(question), name, question)
        self.assertEqual(language("done", ["wo starte ich den quest und was brauche ich"]), "German")
        self.assertEqual(language("done", ["how do i start it"]), "English")
        model = Script([{"tool": "my_items", "names": "shark"}], [])
        await self.ask(model, "wie viele sharks habe ich")
        self.assertTrue(model.last[-1]["content"].endswith("Write the full answer in German."))
        model = Script([])
        await self.ask(model, "how many sharks do i have", [("wie geht das", "So geht das.")])
        self.assertTrue(model.last[-1]["content"].endswith("Write the full answer in English."))

    async def test_a_beginner_gets_no_group_bosses(self):
        self.tools.prices._load = lambda: True
        self.tools.prices.items = {"dragon bones": (1, "Dragon bones", None), "prayer potion(4)": (2, "Prayer potion(4)", None)}
        self.tools.prices.rows = {1: (2600, 2500), 2: (1, 1)}
        self.assertIn("No method", await self.tools.run({"tool": "money_makers", "kind": "combat for beginners"}))
        self.assertIn("for players with boss experience", await self.tools.run({"tool": "money_makers", "kind": "combat"}))
        self.assertEqual(difficulty("Money making guide/Killing the Corporeal Beast", "Combat/High"), "very difficult alone")
        self.assertEqual(difficulty("Money making guide/Barrows", "Combat/High"), "good for a beginner")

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
        self.assertIn("Killing Vorkath [Combat/High, effort High]: about 18.0k for one hour (for players with boss experience; supplies cost 100.0k; recommended: 80 Defence)", text)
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
            self.assertEqual([next(iter(line)) for line in lines], ["step", "step", "text", "answer"])
            await send("and what about the cheap version?")
            self.assertEqual(model.last[1]["content"], "best setup for vorkath")
            self.assertEqual(model.last[2]["content"], model.reply)
            await send("hello", who="2")
            self.assertNotIn("best setup for vorkath", json.dumps(model.last))
            await client.post("/forget", json={"discord": "1"})
            await send("new")
            self.assertNotIn("best setup for vorkath", json.dumps(model.last))
            clock[0] += 29 * 60
            await send("still there")
            self.assertIn('"new"', json.dumps(model.last))
            clock[0] += 31 * 60
            await send("later")
            self.assertEqual(len(model.last), 4)  # system, question, plan, answer now: no old conversation

            async def broken(messages, form):
                raise ModelProblem("The language model does not answer.")
            model.plan = broken
            self.assertEqual((await send("x"))[-1], {"error": "The language model does not answer."})
            self.assertFalse(assistant.turn.locked())

    async def test_the_conversation_stays_while_the_player_is_in_the_voice_channel(self):
        accounts = type("Fake", (), {"player": lambda _, d: self._player(d), "kills": lambda _, d: no_kills()})()
        clock = [NOW]
        model = Script()
        model.plans = [[{"tool": "read_page", "page": "Monkey Madness II/Quick guide", "about": "start"}], []]
        assistant = Assistant(model, self.box, Prices(self.folder), accounts, lambda: clock[0])

        async def say(question, since=None):
            async for _ in assistant.answer("1", question, since):
                pass
            return json.dumps(model.last)

        await say("how do i start mm2", NOW - 60)
        clock[0] += 2 * 3600
        last = await say("and then?", NOW - 60)  # the same visit
        self.assertIn("how do i start mm2", last)
        self.assertIn("earlier in this conversation: Monkey Madness II/Quick guide", last)
        clock[0] += 2 * 3600
        self.assertNotIn("and then?", await say("hello", clock[0] - 60))  # he left and came again
        for n in range(12):
            await say(f"{n} " + "x" * 900)
        talk = assistant.talk("1")
        self.assertLessEqual(len(talk.turns), 6)
        self.assertLessEqual(sum(len(a) + len(b) for a, b in talk.turns), 8000)
        clock[0] += 7 * 3600
        assistant.talk("2")
        self.assertEqual(assistant.memory, {})

    async def test_an_old_search_file_gives_a_clear_message(self):
        with sqlite3.connect(self.folder / "search.db") as db:
            db.execute("UPDATE facts SET value = '1' WHERE name = 'format'")
        db.close()
        assistant = Assistant(Script(), Box(self.folder / "search.db"), Prices(self.folder), type("Fake", (), {"player": lambda _, d: self._player(d)})())
        with self.assertRaisesRegex(ModelProblem, "about a minute"):
            async for _ in assistant.answer("1", "hi"):
                pass

    async def _player(self, discord):
        return self.player if discord == "1" else None

    async def test_the_model_server(self):
        bodies, state = [], {"code": 200}

        async def chat(request):
            bodies.append(await request.json())
            if state["code"] != 200:
                return web.json_response({"error": "x"}, status=state["code"])
            parts = [{"choices": [{"delta": {"content": t}}]} for t in ("<think>x</thi", "nk>Hel", "lo – ü", "<end_of_turn>")]
            return web.Response(text="".join(f"data: {json.dumps(p)}\n\n" for p in [*parts, {"choices": []}]) + "data: [DONE]\n\n", content_type="text/event-stream")

        server = web.Application()
        server.add_routes([web.post("/v1/chat/completions", chat)])
        async with TestServer(server) as running:
            model = LlamaServer(str(running.make_url("")))
            self.assertEqual([t async for t in model.answer([])][1:], ["Hel", "Hello – ü", "Hello – ü"])
            self.assertTrue((await model.plan([], {"type": "object"})).endswith("Hello – ü<end_of_turn>"))
            self.assertEqual(bodies[1]["response_format"]["json_schema"]["schema"], {"type": "object"})
            for code, text in ((503, "still starting"), (400, "shorter")):
                state["code"] = code
                with self.assertRaisesRegex(ModelProblem, text):
                    await model.plan([], {})
        with self.assertRaisesRegex(ModelProblem, "does not answer"):
            await model.plan([], {})
