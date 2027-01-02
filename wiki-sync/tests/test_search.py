"""Invented pages in the format of the wiki. tests/search_questions.py measures with the real wiki copy."""

import sqlite3
import tempfile
import unittest
import zlib
from pathlib import Path

from search.clean import plain, sections
from search.gear import _needs
from search.index import build, key, split
from search.money import number
from search.query import Box, Search

BOSS = """{{External|rs}}
{{Multi Infobox
|text1 = Awake
|item1 = {{Infobox Monster
|version1 = Hard
|version2 = Easy
|name = Grumblor
|image = [[File:Grumblor.png|280px]]
|combat1 = 700
|hitpoints1 = 640
|hitpoints2 = 300
|id1 = 5
}}
|text2 = Asleep
|item2 = {{Infobox NPC|name = Grumblor|examine = It snores.}}
}}
'''Grumblor''' is a [[Troll|big troll]] below [[Mount Test]].<ref>A source</ref>

==Drops==
{{DropsTableHead}}
{{DropsLine|name=Grumble hammer|quantity=1|rarity=1/50}}
{{DropsLine|name=Coins|quantity=100-200|rarity=Common}}
{{DropsTableBottom}}

==Changes==
{{Subject Changes|date=1 January 2020|change=Secret old text}}
===More changes===
Also old.
"""
STRATEGY = """Grumblor is slow.
==Equipment==
{{Recommended equipment
|style = Melee
|weapon1 = {{plink|Grumble hammer}} / {{plink|Other hammer}}{{efn|Only with gloves.}}
|weapon2 = {{plink|Bronze sword|txt=Sword}}
|head1 = {{plink|Troll hat}}
}}
==The fight==
{| class="wikitable"
! Attack !! What to do
|-
| Stomp || Walk away {{SCP|Agility|50}}
|-
| colspan="1" | Roar || Pray
|}
"""
PAGES = {
    "Grumblor": BOSS,
    "Grumblor/Strategies": STRATEGY,
    "Grumble hammer": "{{Infobox Item|name = Grumble hammer|members = Yes|id = 7}}\nThe '''Grumble hammer''' requires 60 [[Strength]].\n==Combat stats==\n{{Infobox Bonuses|astab = 0|acrush = +88|str = 80|slot = weapon}}\n==Special attack==\nIt has a [[special attack]], Grumble, which lowers Defence by 10%.",
    "Big Quest": "{{Infobox Quest|name = Big Quest}}\n==Details==\n{{Quest details\n|start = Talk to [[Bob]].\n|requirements = *{{SCP|Magic|75|link=yes}} {{Boostable|no}}\n|items = *A pickaxe}}",
    "Big Quest/Quick guide": "==Details==\n{{Quest details page|Big Quest}}\n==Walkthrough==\n{{Checklist|\n*Talk to [[Bob]] in the castle.\n*Kill the rat.}}",
    "Money making guide/Killing Grumblor": "{{Mmgtable\n|Activity = Killing [[Grumblor]]\n|kph = {{#expr:2*(30/2)}}\n|isperkill = y\n|Input1 = Prayer potion(4)\n|Input1num = 2\n|Output1 = Grumble hammer\n|Output1num = {{#expr:1/50}}\n|Details = Good money.\n==See also==\n* [[Other guide]]\n}}",
    "Money making guide": "A list of ways to make money.",
    "Grumblor (League)": "{{Infobox Monster|name = Grumblor|hitpoints = 9999}}\nOnly in a league: Grumblor Grumblor Grumblor.",
    "Hammer shop": "{{Infobox shop|name = Hammer shop}}\n==Stock==\n{{StoreTableHead|sellmultiplier=1000}}\n{{StoreLine|name=Grumble hammer|stock=5|restock=100}}\n{{StoreTableBottom}}",
    "Pay-to-play Agility training": "Run around a course to train Agility.",
    "Hammer": "'''Hammer''' may refer to:\n* [[Grumble hammer]]\n{{Disambig}}",
}
NAMES = [("Grumbler", "Grumblor", None), ("GH", "Grumble hammer", None), ("Grumblor fight", "Grumblor/Strategies", "The fight"), ("Grumble hamer", "Grumble hammer", None)]


def make(folder: Path, pages: dict[str, str] = PAGES) -> Path:
    db = sqlite3.connect(folder / "pages.db")
    db.executescript("DROP TABLE IF EXISTS pages; DROP TABLE IF EXISTS redirects; CREATE TABLE pages (id INTEGER PRIMARY KEY, title, revision, changed, text); CREATE TABLE redirects (name, title, heading)")
    db.executemany("INSERT INTO pages VALUES (?, ?, 1, '', ?)", [(n, t, zlib.compress(c.encode())) for n, (t, c) in enumerate(pages.items(), 1)])
    db.executemany("INSERT INTO redirects VALUES (?, ?, ?)", NAMES)
    db.commit()
    db.close()
    build(folder / "pages.db", folder / "search.db")
    return folder / "search.db"


class CleanTest(unittest.TestCase):
    def text(self, title: str) -> dict[str, str]:
        return {part.heading: part.text for part in sections(PAGES[title], PAGES.get)}

    def test_a_box_inside_a_box_with_two_versions(self) -> None:
        parts = self.text("Grumblor")
        self.assertIn("hitpoints (Hard): 640\nhitpoints (Easy): 300", parts[""])
        self.assertIn("examine: It snores.", parts[""])
        self.assertIn("Grumblor is a big troll below Mount Test.", parts[""])
        self.assertNotIn("File:", parts[""])
        self.assertEqual(parts["Drops"], "Drop: Grumble hammer (quantity 1, rarity 1/50)\nDrop: Coins (quantity 100-200, rarity Common)")
        self.assertNotIn("old", " ".join(parts.values()).lower())

    def test_gear_and_tables(self) -> None:
        parts = self.text("Grumblor/Strategies")
        self.assertIn("Recommended equipment, Melee (best first):\nhead: 1. Troll hat\nweapon: 1. Grumble hammer / Other hammer (note: Only with gloves.); 2. Sword", parts["Equipment"])
        self.assertEqual(parts["The fight"], "Attack: Stomp; What to do: Walk away Agility 50\nAttack: Roar; What to do: Pray")

    def test_a_quick_guide_has_the_requirements_of_the_quest(self) -> None:
        parts = self.text("Big Quest/Quick guide")
        self.assertIn("Magic 75 (cannot be boosted)", parts["Details"])
        self.assertEqual(parts["Walkthrough"], "- Talk to Bob in the castle.\n- Kill the rat.")

    def test_a_money_guide_with_a_heading_inside_its_box(self) -> None:
        text = self.text("Money making guide/Killing Grumblor")[""]
        self.assertIn("Kills for each hour: 30\nUses for each kill: 2 x Prayer potion(4)\nGives for each kill: 0.02 x Grumble hammer\nGood money.", text)

    def test_damaged_code_does_not_stop_the_reader(self) -> None:
        for code in ("{{Open|a=b", "}} text {{", "{| \n| a", "[[Link", "{{#expr:9**9**9}} x", "{{#expr:1/0}} x", "=====", "{{a|{{b|{{c}}", "<ref>x"):
            self.assertIsInstance(sections(code * 3), list)
        self.assertNotIn("1", plain("{{#expr:__import__('os')}}"))

    def test_split_keeps_rows_whole(self) -> None:
        lines = [f"row {n}: " + "x" * 90 for n in range(50)]
        parts = split("\n".join(lines))
        self.assertEqual("\n".join(parts).split("\n"), lines)
        self.assertTrue(all(len(p) <= 1600 for p in parts))
        self.assertEqual("".join(split("word " * 1000)).replace(" ", ""), "word" * 1000)


class SearchTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.search = Search(make(self.folder))
        self.addCleanup(self.search.close)

    def first(self, question: str) -> tuple[str, str]:
        hit = self.search.find(question)[0]
        return hit.title, hit.heading

    def test_the_guide_that_the_player_wants(self) -> None:
        self.assertEqual(self.first("what gear for grumblor?"), ("Grumblor/Strategies", "Equipment"))
        self.assertEqual(self.first("how many hitpoints does Grumblor have"), ("Grumblor", ""))
        self.assertEqual(self.first("what is the first step of Big Quest?")[0], "Big Quest/Quick guide")
        self.assertEqual(self.first("how much money is killing grumblor")[0], "Money making guide/Killing Grumblor")
        self.assertEqual(self.first("fastest way to train agility")[0], "Pay-to-play Agility training")
        self.assertEqual(self.first("what does the grumble hammer spec do"), ("Grumble hammer", "Special attack"))

    def test_nicknames_and_typing_errors(self) -> None:
        for name in ("grumble hamer", "GRUMBLE HAMMER", "grumblehammer", "grumble hammers"):
            self.assertEqual(self.first(f"stats of {name}"), ("Grumble hammer", "Combat stats"), name)
        self.assertEqual(self.first("hp of grumbler")[0], "Grumblor")

    def test_where_an_item_comes_from(self) -> None:
        hit = self.search.find("where do i get a grumble hammer")[0]
        self.assertEqual((hit.title, hit.heading), ("Grumble hammer", "Item sources"))
        self.assertIn("- dropped by Grumblor (quantity 1, chance 1/50)", hit.text)
        self.assertIn("- sold by Hammer shop", hit.text)

    def test_league_pages_and_lists_come_last(self) -> None:
        titles = [hit.title for hit in self.search.find("grumblor hitpoints")]
        self.assertGreater(titles.index("Grumblor (League)") if "Grumblor (League)" in titles else 99, titles.index("Grumblor"))
        self.assertNotEqual(self.first("hammer")[0], "Hammer")

    def test_strange_questions(self) -> None:
        for question in ("", "???", "the", '" OR 1=1 --', "NEAR(a b) AND *", "a" * 5000, "что это", "'"):
            self.assertIsInstance(self.search.find(question), list)

    def test_a_new_file_is_used_without_a_restart(self) -> None:
        box = Box(self.folder / "search.db")
        self.assertIs(box.fresh(), box.fresh())
        make(self.folder, {**PAGES, "Newthing": "'''Newthing''' is a completely new page in the game."})
        self.assertEqual(box.fresh().find("newthing")[0].title, "Newthing")
        box.search.close()
        self.assertIsNone(Box(self.folder / "absent.db").fresh())

    def test_typing_errors_and_unwanted_words(self) -> None:
        self.assertEqual(self.first("whats the best setup for grumblro, non-melee"), ("Grumblor/Strategies", "Equipment"))
        self.assertNotIn("Melee", [hit.title for hit in self.search.find("grumblor gear, no melee")])
        self.assertEqual(self.first("grumbel hammer")[0], "Grumble hammer")

    def test_the_levels_of_gear(self) -> None:
        for text, needs in (
            ("requires [[Attack]] and [[Strength]] levels of 75 to wield.", {"Attack": 75, "Strength": 75}),
            ("uses javelins, requiring level 65 in [[Ranged]] to wield.", {"Ranged": 65}),
            ("is used for spells. It requires 64 [[Smithing]] to make.", {}),
            ("is a hammer. To wield it, a player must have 70 [[Attack]] and [[Strength]].", {"Attack": 70, "Strength": 70}),
            ("can only be wielded by players who have an [[Attack]] level of at least 60.", {"Attack": 60}),
        ):
            self.assertEqual(_needs(f"{{{{Infobox Item}}}}\nThe '''thing''' {text}\n==Stats==\n"), needs, text)

    def test_the_numbers_of_gear(self) -> None:
        gear = self.search.gear("GH")
        self.assertEqual((gear["slot"], gear["needs"], gear["acrush"], gear["str"]), ("weapon", {"Strength": 60}, 88, 80))
        self.assertIsNone(self.search.gear("Grumblor"))
        self.assertIsNone(self.search.gear("no such thing"))

    def test_read_one_page(self) -> None:
        page = self.search.read("grumblor/strategies", "equipment", limit=10)
        self.assertEqual((page["title"], [h for h, _ in page["parts"]]), ("Grumblor/Strategies", ["Equipment"]))
        self.assertIn("The fight", page["headings"])
        self.assertGreater(len(self.search.read("Grumblor/Strategies")["parts"]), 1)
        self.assertIsNone(self.search.read("zzzzqqqq"))

    def test_a_money_guide_as_numbers(self) -> None:
        way = next(m for m in self.search.methods() if m["title"].endswith("Killing Grumblor"))
        self.assertEqual(way["uses"], [["Prayer potion(4)", 60.0, None]])
        self.assertEqual(way["gives"], [["Grumble hammer", 0.6, None]])

    def test_only_real_calculations(self) -> None:
        self.assertEqual(number("1,500*2"), 3000)
        self.assertEqual(number("(1/2)^3"), 0.125)
        for text in ("9^9^9", "9**9**9**9", "__import__('os')", "1/0", "", "5 kills", "9" * 500):
            self.assertIsNone(number(text), text)

    def test_names_are_compared_without_signs(self) -> None:
        self.assertEqual(key("Kree'arra"), key("kreearra"))
        self.assertEqual(key("Salve amulet(ei)"), "salve amulet ei")


if __name__ == "__main__":
    unittest.main()
