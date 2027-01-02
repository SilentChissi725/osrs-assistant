"""What the language model can look up. All of it only reads."""

from __future__ import annotations

import re
from typing import Any, Awaitable, Callable

from search.query import Search
from search.quests import label

from .damage import weapons
from .diaries import diary_check
from .marks import SKILLS, mark
from .money import KINDS, money_makers
from .player import STYLES, Player, amount
from .prices import Prices
from .quests import Quests
from .steps import Place, next_steps, read_steps

MAX_RESULT = 6500  # characters for one lookup

# The model must see this text: the form of its plan forces the names, but the model does not see the form.
GUIDE = """search_wiki {"query"}: search the OSRS Wiki. Write a short, clear query with the correct names of the game.
quest_check {"quest"}: all requirements of one quest compared with this player: levels, earlier quests, items in the bank. Use it for "can I do", "what do I need", and questions about the items. Not for "how do I start". Also for an achievement diary: "Hard Ardougne Diary".
quest_steps {"quest", "last"}: how to start a quest, and its next steps. Use it for "how do I start", "what now", "next step" and "I did ...". It knows which steps the player got before. "last" is what the player did last, in his own words, also if he waits for something. Empty if he only says "done" or "what now".
next_quests {}: which quests this player can do now, and which are near.
read_page {"page", "about"}: read one wiki page. Good pages: "<Boss>/Strategies" for gear and tactics, "<Item>" for stats and sources, "<Skill> training", "Money making guide". "about" says which part you need.
my_gear {"style"}: the best melee, ranged or magic gear that this player has, for each slot, with special effects, prayers, potions and food. Use it for each question about gear or setups.
upgrades {"style"}: better melee, ranged or magic armour and jewellery that this player can wear and buy with his money now. For "what should I upgrade", use it together with weapons.
weapons {"style", "against", "names"}: which melee, ranged or magic weapon does the most damage for this player, what he can buy, and what to save for. "against" is the name of a boss or monster, or empty. "names": the weapons that the player named, or empty. Use it for each question about a weapon: which one, is X better than Y, what next.
my_items {"names"}: how many of some items the player has. Example: "shark, prayer potion". Empty: the most valuable items.
my_progress {"about", "words"}: diaries, combat achievements, slayer or the quest list of this player. "words" is a name, or empty for a list.
my_kills {}: how often the player killed each boss. Use it to know if the player is a beginner at bosses.
money_makers {"kind"}: the most profitable methods that this player can do now, with the profit for one hour at current prices. "kind" is any, skilling, combat, afk (relaxed, few clicks), or combat for beginners (use this one if the player is new to bosses). Use it for each question about making money.
prices {"names"}: current Grand Exchange prices. Example: "Rune crossbow, Dragon bones"."""

_text = {"type": "string", "maxLength": 120}


def _form(tool: str, **fields: Any) -> dict[str, Any]:
    fields = {"tool": {"const": tool}, **fields}
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


FORMS = [
    _form("search_wiki", query=_text),
    _form("quest_check", quest=_text),
    _form("quest_steps", quest=_text, last=_text),
    _form("next_quests"),
    _form("read_page", page=_text, about=_text),
    _form("my_gear", style={"enum": list(STYLES)}),
    _form("upgrades", style={"enum": list(STYLES)}),
    _form("weapons", style={"enum": list(STYLES)}, against=_text, names=_text),
    _form("my_items", names=_text),
    _form("my_progress", about={"enum": ["quests", "diaries", "combat achievements", "slayer"]}, words=_text),
    _form("my_kills"),
    _form("money_makers", kind={"enum": list(KINDS)}),
    _form("prices", names=_text),
]


class Tools:
    def __init__(self, search: Search, player: Player | None, prices: Prices, kills: Callable[[], Awaitable[str]]) -> None:
        self.search, self.player, self.prices, self.kills = search, player, prices, kills
        self.quests = Quests(search.quests(), player, prices.exact)
        self.places: dict[str, Place] = {}  # for each quest, the steps that the player got before this question
        self.given: dict[str, Place] = {}  # the steps that he gets now. Two lookups in one question must not go two parts further.
        self.pages: dict[str, str] = {}  # title and link of the pages that the model saw, for the sources
        self.read: list[str] = []  # the pages that it opened itself

    @staticmethod
    def label(call: dict[str, Any]) -> str:
        """What the player sees while the assistant works."""
        tool = call["tool"]
        return {
            "search_wiki": lambda: f"Searching the wiki: {call['query']}",
            "quest_check": lambda: f"Comparing your account with the quest: {call['quest']}",
            "quest_steps": lambda: f"Looking for your next step: {call['quest']}",
            "next_quests": lambda: "Looking which quests you can do",
            "read_page": lambda: f"Reading: {call['page']}",
            "my_gear": lambda: f"Looking at your {call['style']} gear",
            "upgrades": lambda: f"Looking for better {call['style']} gear for your money",
            "weapons": lambda: f"Calculating the damage of {call['style']} weapons" + (f" against {call['against']}" if call["against"] else ""),
            "my_items": lambda: f"Looking in your bank: {call['names']}",
            "my_progress": lambda: f"Looking at your {call['about']}",
            "my_kills": lambda: "Looking at your boss kills",
            "money_makers": lambda: "Calculating what makes money for you",
            "prices": lambda: f"Checking prices: {call['names']}",
        }[tool]()

    async def run(self, call: dict[str, Any]) -> str:
        tool = call["tool"]
        if (tool.startswith("my_") or tool in ("upgrades", "weapons")) and not self.player:
            return "No account of the player is linked. General advice only. The player can link one with /register."
        if tool == "quest_check" and "diary" in call["quest"].lower() and self.player:
            text, page = diary_check(self.search, call["quest"], self.player, self.quests)
            if page:
                self._opened(page, "https://oldschool.runescape.wiki/w/" + page.replace(" ", "_"))
            return text
        if tool == "quest_check":
            text, page = self.quests.check(label(re.sub(r"(?i)/(quick|full) guide$", "", self._title(call["quest"]) or call["quest"])))
            if page:
                self._opened(page, "https://oldschool.runescape.wiki/w/" + page.replace(" ", "_").replace("?", "%3F"))
            return text
        if tool == "quest_steps":
            return self._steps(call["quest"], call["last"])
        if tool == "next_quests":
            return self.quests.next()
        if tool == "search_wiki":
            return self._facts(self._search(call["query"]))
        if tool == "read_page":
            return self._facts(self._read(call["page"], call["about"]))
        if tool == "my_gear":
            return self.player.gear(call["style"], self.search.gear)
        if tool == "weapons":
            target = self.search.monster(call["against"]) if call["against"].strip() else None
            text = weapons(call["style"], self.player, self.search.all_gear(), self.search.gear, self._weapon_price, target, self._named(call["names"]), self._source)
            if call["against"].strip() and not target:
                text = f'The defence of "{call["against"]}" is not known. General numbers:\n{text}'
            return text + ("\nThis player is an ironman: he cannot buy these. Prices only show how rare they are." if self.player.alone else "")
        if tool == "upgrades":
            if self.player.alone:
                return "This player is an ironman: he cannot buy gear. Use my_gear, and search_wiki for the ironman guide of the next upgrade."
            return self.player.upgrades(call["style"], self.search.all_gear(), self.prices.exact, stats=self.search.gear)
        if tool == "my_items":
            return self.player.find(call["names"], self._title)
        if tool == "my_progress":
            return self.player.progress(call["about"], call["words"], self._title)
        if tool == "my_kills":
            return await self.kills()
        if tool == "money_makers":
            text, titles = money_makers(self.search.methods(), self.player, self.prices, call["kind"], self.search.gear)
            self.pages.update(titles)
            return text + (f"\n\n{self._read('Ironman money making guide', 'money')}" if self.player and self.player.alone else "")
        return self.prices.text([n.strip() for n in re.split(r"[,;]", call["names"]) if n.strip()])

    def _title(self, name: str) -> str | None:
        """The correct name for a nickname or an old name."""
        page = self.search.page_of(name)
        return self.search.pages[page][0] if page else None

    def _named(self, names: str) -> list[tuple[str, dict[str, Any]]]:
        found = []
        for wish in [n.strip() for n in re.split(r"[,;/]| and | or | vs ", names) if n.strip()][:5]:
            title = next(iter(self.search.meant(wish).values()), None) or self._title(wish)
            numbers = self.search.gear(title) if title else None
            if numbers and numbers["slot"] in ("weapon", "2h"):
                found.append((title, numbers))
        return found

    def complete(self, calls: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
        """If the player compares weapons, calculate them. The small model often reads only their pages, and then guesses which one is better."""
        if not self.player:
            return calls
        low = f" {text.lower()} "
        everything = self.search.all_gear()
        fits = lambda name: everything.get(name, {}).get("slot") in ("weapon", "2h") and len(name) > 5  # noqa: E731
        named = [name for name in self.search.meant(text).values() if fits(name)]
        for name in sorted(filter(fits, everything), key=len, reverse=True):
            if name.lower() in low and re.search(rf"(?<!\w){re.escape(name.lower())}(?!\w)", low):
                low = low.replace(name.lower(), " | ")
                named.append(name)
        named = list(dict.fromkeys(named))[:4]
        if not named or (len(named) == 1 and not re.search(r"better|worth|upgrade|best|\bbuy\b|compare|\bvs\b|versus|replace|\binto\b|\bdps\b", low)):
            return calls
        against = ""
        for page in sorted(pages := self.search.names(low), key=lambda p: -pages[p]):
            if (monster := self.search.monster(title := self.search.pages[page][0])) and monster["hitpoints"] >= 100:
                against = title
                break
        made = []
        for style in STYLES:
            names = [name for name in named if _style(everything[name]) == style]
            if names:
                old = next((c for c in calls if c["tool"] == "weapons" and c["style"] == style), {})
                made.append({"tool": "weapons", "style": style, "against": old.get("against") or against, "names": ", ".join(names)})
        rest = [c for c in calls if not (c["tool"] == "weapons" and c["style"] in {m["style"] for m in made}) and not (c["tool"] == "read_page" and self._title(c["page"]) in named)]
        return (made + rest)[:4]

    def _source(self, name: str) -> str:
        """One sentence of the wiki about where an item comes from, and the Slayer level of the monster."""
        page = self.search.page_of(name)
        first = self.search.db.execute("SELECT text FROM parts WHERE page = ? ORDER BY id LIMIT 1", (page,)).fetchone() if page else None
        sentence = next((s for s in re.split(r"(?<=[.])\s|\n", first[0]) if not re.match(r"[a-z]", s) and re.search(r"\bdrop|reward|created|\bmade\b|combin|purchased|obtained|received", s)), "") if first else ""
        slayer = self.player.levels().get("Slayer", 99) if self.player else 99
        for word in dict.fromkeys(re.findall(r"[A-Z][\w']+(?: [A-Z][\w']+)*", sentence)):
            other = self.search.page_of(word)
            text = self.search.db.execute("SELECT text FROM parts WHERE page = ? ORDER BY id LIMIT 1", (other,)).fetchone() if other else None
            level = re.search(r"Slayer level needed: (\d+)", text[0]) if text else None
            if level and int(level[1]) > slayer:
                return f"CANNOT GET IT YET: {word} needs {level[1]} Slayer, he has {slayer}"
        return " ".join(sentence.split("\n")[-1].split())[:230]

    def _weapon_price(self, name: str) -> tuple[int, int] | None:
        """Many weapons are sold without charges, and then they have a different name."""
        other = {"Trident of the Swamp": "Uncharged toxic trident", "Trident of the Seas": "Trident of the Seas (full)"}.get(name)
        for title in filter(None, (name, other, *(f"{name} ({state})" for state in ("uncharged", "empty", "inactive")))):
            if price := self.prices.exact(title):
                return price
        return None

    def meant(self, question: str) -> dict[str, str]:
        return self.search.meant(question)

    def _facts(self, text: str) -> str:
        """Writes into a wiki text what it means for this player: what he has, and what he cannot kill yet."""
        if not self.player:
            return text
        slayer = self.player.levels().get("Slayer")

        def drop(match: re.Match[str]) -> str:
            page = self.search.page_of(match[1])
            first = self.search.db.execute("SELECT text FROM parts WHERE page = ? ORDER BY id LIMIT 1", (page,)).fetchone() if page else None
            level = re.search(r"Slayer level needed: (\d+)", first[0]) if first else None
            return f"{match.group()} (needs {level[1]} Slayer)" if level and slayer and int(level[1]) > slayer else match.group()

        text = re.sub(r"dropped by ([^(\n\[]+?)(?= \(|\n|$)", drop, text)
        own = self.player.items()
        for title in dict.fromkeys(re.findall(r"^\[([^\]>]+?)(?: > [^\]]*)?\]$", text, re.M)):
            if title in own:
                text += f"\n[The player HAS this already: {title} x{own[title]['quantity']}]"
        return mark(text, self.player, self.quests)

    def _opened(self, title: str, link: str) -> None:
        self.pages[title] = link
        if title not in self.read:
            self.read.append(title)

    def _search(self, query: str) -> str:
        hits = self.search.find(query)
        if not hits:
            return "Nothing found. Try the correct name of the item, boss or quest."
        lines, size = [], 0
        for hit in hits:
            if size + len(hit.text) > MAX_RESULT and lines:
                lines.append(f"Also found, not shown: {hit.title}")
                continue
            self.pages[hit.title] = hit.link
            lines.append(f"[{hit.title}{' > ' + hit.heading if hit.heading else ''}]\n{hit.text}")
            size += len(hit.text)
        return "\n\n".join(dict.fromkeys(lines))

    def _steps(self, quest: str, last: str) -> str:
        name = self.quests.name(label(re.sub(r"(?i)/(quick|full) guide$", "", self._title(quest) or quest)))
        if not name:
            return f'There is no quest "{quest}". Use search_wiki to find its correct name.'
        page = self.quests.known[name]["page"]
        found = self.search.read(page + "/Quick guide", limit=200_000) if self.search.page_of(page + "/Quick guide") else None
        if not found:
            return self._read(page, last or "walkthrough")
        self._opened(found["title"], found["link"])
        steps = read_steps(found["parts"])
        if not steps:
            return self._read(page, last or "walkthrough")
        before = self.places.get(name)
        text, now = next_steps(name, steps, self.quests.state(name) if self.player else None, last, before, self.quests.absent(name))
        if now:
            self.given[name] = now
        # The items are only interesting at the start. Later the player has used some of them.
        return text if before or last.strip() else f"{text}\n{self.quests.missing(name)}"

    def _read(self, page: str, about: str) -> str:
        quest, _, guide = page.partition("/")
        if guide.lower().endswith("guide") and not self.search.page_of(page) and (name := self.quests.name(label(self._title(quest) or quest))):
            page = self.quests.known[name]["page"] + "/Quick guide"  # "Dragon Quest 2/Quick guide"
        skill = re.match(rf"(?i)({SKILLS})\b.*(?:training|experience|guide|methods|level)", page)
        if skill and not self.search.page_of(page):
            page = f"Pay-to-play {skill[1].capitalize()} training"  # "Magic experience guide"
        found = self.search.read(page, about, MAX_RESULT)
        if not found:
            return f'There is no page "{page}".\n' + self._search(f"{page} {about}")
        title = found["title"]
        self._opened(found["title"], found["link"])
        text = "\n\n".join(f"[{found['title']}{' > ' + heading if heading else ''}]\n{part}" for heading, part in found["parts"])
        shown = {heading for heading, _ in found["parts"]}
        more = [h for h in found["headings"] if h not in shown][:25]
        text += self._about_item(title, text)
        if re.search(r"(?:may|can) (?:also )?refer to", text[:400]):
            # A list of meanings: the model explained "pure" from one line.
            word = title.split(" (")[0].lower()
            for other in [o for o in dict.fromkeys(re.findall(r"^- ([^,\n]+),", text, re.M)) if word in o.lower()][:3]:
                if part := self.search.read(other, "", 1200):
                    self.pages[part["title"]] = part["link"]
                    text += f"\n\n[{part['title']}]\n{part['parts'][0][1][:1200]}"
        return text + (f"\n\nOther parts of this page: {'; '.join(more)}" if more else "")

    def _about_item(self, title: str, text: str) -> str:
        """What the page of an item does not say: the price of now, and the whole row of quests before it."""
        added = ""
        if self.player and not self.player.alone and (price := self.prices.exact(title)):
            added += f"\n[Price on the Grand Exchange now: {amount(price[0])} coins]"
        if self.search.gear(title):
            names = "|".join(re.escape(name) for name in sorted(self.quests.known, key=len, reverse=True))
            if names and (quest := re.search(rf"complet\w+ (?:of )?(?:the )?(?:entire |whole )?({names})(?!\w)", text)):
                added += f"\n[{self.quests.chain(quest[1])}]"
        return added


def _style(numbers: dict[str, Any]) -> str:
    kind = numbers.get("kind", "")
    return "ranged" if kind in ("bow", "crossbow", "thrown") else "magic" if "powered" in kind else "melee"
