"""Changes the code of a wiki page into plain text, divided by heading.

The wiki builds much of its content with templates such as {{DropsLine|name=...}}. This file knows the
templates that hold facts. It leaves out the ones that are only decoration or links to other pages.
"""

from __future__ import annotations

import html
import re
from typing import Callable, NamedTuple

GAP = "\x00"  # stands for "|" in text that is not a separator
TABLE, TABLE_END = "\x01", "\x02"
HEADING = "\x03"

# Templates without facts for a player: pictures, sources, navigation, the history of pictures.
DROP = {
    "external", "map", "clear", "reflist", "sic", "subject changes", "subject changes header", "subject changes footer",
    "music changes", "music changes header", "music changes footer", "hastranscript", "otheruses", "confuse", "gone", "cache",
    "disambig", "synced switch", "notelist", "listen", "hastask", "hasstrategy", "has quick guide", "quick guide", "sync",
    "defaultsort", "pagename", "refn", "namedref", "calendar", "date page", "timeline", "sfxline", "sfxtablehead", "sfxtablebottom",
    "droplogproject", "average drop value", "costume storage", "used in recommended equipment", "no official name", "prifddinas",
    "objecttablehead", "objecttablebottom", "loctablehead", "loctablebottom", "dropstablehead", "dropstablebottom",
    "itemspawntablehead", "itemspawntablebottom", "costtablehead", "costtablebottom", "storetablebottom", "collection log list",
    "questreqstart", "nbsp", "dropstablehead2", "drop sources", "uses material list", "store locations list", "shops",
    "combat achievements list", "combat achievements", "redirect", "leagueregion", "mapframe", "relativelocation", "chathead",
    "youtube", "stub", "future", "main", "seealso", "see also", "for", "about", "distinguish", "toc", "tocright",
}
# Fields of information boxes without facts for a player.
SKIP_FIELD = re.compile(
    r"(image|img|icon|id|pic|map|mapid|plane|x|y|mtype|leagueregion|update|removal|options|sound|gemw|exchange|noteable|stackable|bankable|"
    r"placeholder|destroy|dropversion|chathead|altimage|equipimage|width|height|zoom|aka|smwname|gemwname|nobank|version|defver|default|"
    r"text|raw|align|nototals|\w*cost|ticks|bucket.*|startmap|cat|xpbonus|size|respawn|namenotes|quantitynotes|raritynotes|style name|sellmultiplier|buymultiplier|delta)$"
)
FIELD = {
    "astab": "stab attack bonus", "aslash": "slash attack bonus", "acrush": "crush attack bonus", "amagic": "magic attack bonus",
    "arange": "ranged attack bonus", "dstab": "stab defence", "dslash": "slash defence", "dcrush": "crush defence",
    "dmagic": "magic defence", "drange": "ranged defence", "str": "strength bonus", "rstr": "ranged strength bonus",
    "mdmg": "magic damage bonus (%)", "prayer": "prayer bonus", "slot": "equipment slot", "speed": "attack speed (ticks)",
    "attackrange": "attack range", "combatstyle": "combat style", "members": "members only", "combat": "combat level",
    "dlight": "ranged defence (light)", "dstandard": "ranged defence (standard)", "dheavy": "ranged defence (heavy)",
    "attack speed": "attack speed (ticks)", "slaylvl": "Slayer level needed", "slayxp": "Slayer XP", "assignedby": "Slayer Masters",
    "immunepoison": "immune to poison", "immunevenom": "immune to venom", "immunecannon": "immune to cannon", "immunethrall": "immune to thralls",
    "elementalweaknesstype": "elemental weakness", "elementalweaknesspercent": "elemental weakness (%)", "poisonresistance": "poison resistance (%)",
    "venomresistance": "venom resistance (%)", "value": "value (coins)", "exp": "XP", "kph": "kills for each hour", "tradeable": "tradeable",
}
MONSTER_FIELD = {
    "att": "Attack level", "str": "Strength level", "def": "Defence level", "mage": "Magic level", "range": "Ranged level",
    "attbns": "attack bonus", "strbns": "strength bonus", "mbns": "magic strength bonus", "rngbns": "ranged strength bonus",
}
SLOTS = ("head", "neck", "cape", "body", "legs", "weapon", "shield", "ammo", "hands", "feet", "ring", "special")


class Part(NamedTuple):
    heading: str
    text: str


def _args(body: str) -> tuple[str, list[str], dict[str, str]]:
    name, *rest = body.split("|")
    places, named = [], {}
    for piece in rest:
        key, sign, value = piece.partition("=")
        if sign and re.fullmatch(r"[\w :/\-]{1,40}", key.strip()) :
            if key.strip().isdigit():
                places.append(value.strip())
            else:
                named[key.strip().lower()] = value.strip()
        else:
            places.append(piece.strip())
    return name.strip().replace("_", " ").lower(), places, named


def _box(named: dict[str, str], names: dict[str, str]) -> str:
    """One line for each field. "combat1" and "combat2" belong to "version1" and "version2"."""
    versions = {key[7:]: value for key, value in named.items() if re.fullmatch(r"version\d+", key)}
    lines = []
    for key, value in named.items():
        base, number = re.fullmatch(r"(.*?)(\d*)", key).groups()
        if not value or value.lower() in ("n/a", "?") or SKIP_FIELD.fullmatch(base.strip()):
            continue
        label = names.get(base) or FIELD.get(base) or base
        if number and versions:
            label += f" ({versions.get(number, number)})"
        elif number:
            label += f" {number}"
        lines.append(f"{label}: {value}")
    return "\n" + "\n".join(lines) + "\n" if lines else ""


def _boxes(named: dict[str, str]) -> str:
    """More than one box in one place, for example the awake and the sleeping form of a boss."""
    return "\n".join(f"{named.get('text' + key[4:], '')}\n{value}" for key, value in named.items() if re.fullmatch(r"item\d*", key) and value)


def _sum(text: str) -> str:
    """{{#expr:2*(1/30)}}: only numbers and signs, so it is safe to calculate."""
    if not re.fullmatch(r"[\d.+*/() -]{1,200}", text) or "**" in text or "//" in text:
        return text
    try:
        return f"{eval(text, {'__builtins__': {}}):.4g}"  # noqa: S307
    except (SyntaxError, ZeroDivisionError, TypeError, ValueError, OverflowError):
        return text


def _money(named: dict[str, str]) -> str:
    """A money making guide: what you need, what goes in and what comes out in one hour."""
    lines = [f"{label}: {named[key]}" for key, label in (("activity", "Method"), ("skill", "Skills"), ("item", "Items"), ("quest", "Quests"),
             ("other", "Other"), ("intensity", "Intensity"), ("kph", "Kills for each hour"), ("location", "Location"), ("category", "Category")) if named.get(key)]
    for kind in ("input", "output"):
        rows = []
        for number in range(1, 80):
            if named.get(f"{kind}{number}"):
                rows.append(f"{named.get(f'{kind}{number}num', '1')} x {named[f'{kind}{number}']}")
        if rows:
            each = "for each kill" if named.get("isperkill") else "for each hour"
            lines.append(f"{'Uses' if kind == 'input' else 'Gives'} {each}: " + "; ".join(rows))
    return "\n" + "\n".join(lines) + "\n" + named.get("details", "") + "\n"


def _equipment(named: dict[str, str]) -> str:
    """The gear table of a strategy page. 1 is the best item for the slot."""
    lines = [f"Recommended equipment, {named.get('style') or 'general'} (best first):"]
    for slot in SLOTS:
        choice = [named[f"{slot}{n}"] for n in range(1, 12) if named.get(f"{slot}{n}")]
        if choice:
            lines.append(f"{slot}: " + "; ".join(f"{n}. {' '.join(item.split())}" for n, item in enumerate(choice, 1)))
    return "\n" + "\n".join(lines) + "\n"


def _line(kind: str) -> Callable[[list[str], dict[str, str]], str]:
    """A row of a table: drops, shops, places."""
    def render(places: list[str], named: dict[str, str]) -> str:
        name = named.pop("name", "") or (places[0] if places else "")
        facts = ", ".join(f"{FIELD.get(k, k)} {v}" for k, v in named.items() if v and not SKIP_FIELD.fullmatch(re.sub(r"\d+$", "", k)))
        return f"\n{kind}: {name}" + (f" ({facts})" if facts else "") + "\n"
    return render


def _first(places: list[str], named: dict[str, str]) -> str:
    return named.get("txt") or (places[1] if len(places) > 1 and places[1] else places[0] if places else "")


RENDER: dict[str, Callable[[list[str], dict[str, str]], str]] = {
    "scp": lambda p, n: " " + " ".join(p[:2]) + " ",
    "plink": lambda p, n: n.get("txt") or (p[0] if p else ""),
    "plinkp": lambda p, n: n.get("txt") or (p[0] if p else ""),
    "plinkt": lambda p, n: n.get("txt") or (p[0] if p else ""),
    "ilink": lambda p, n: n.get("txt") or (p[0] if p else ""),
    "clink": lambda p, n: n.get("txt") or (p[0] if p else ""),
    "coins": lambda p, n: f"{p[0]} coins" if p else "coins",
    "nocoins": lambda p, n: f"{p[0]} coins" if p else "coins",
    "gep": lambda p, n: f"price of {p[1] + ' ' if len(p) > 1 else ''}{p[0]}" if p else "",
    "fairycode": lambda p, n: "fairy ring code " + "".join(p).upper(),
    "floornumber": lambda p, n: "floor " + (p[0] if p else n.get("uk", "")),
    "yes": lambda p, n: "yes " + " ".join(p), "no": lambda p, n: "no " + " ".join(p), "na": lambda p, n: "",
    "boostable": lambda p, n: {"yes": "(can be boosted)", "no": "(cannot be boosted)"}.get(p[0].lower() if p else "", ""),
    "efn": lambda p, n: f" (note: {p[0]})" if p and p[0] else "",
    "colour": lambda p, n: p[-1] if p else "", "color": lambda p, n: p[-1] if p else "",
    "wp": _first, "rsl": _first, "mes": lambda p, n: '"' + " ".join(p) + '"',
    "chat option": lambda p, n: " (chat: " + " | ".join(p) + ")",
    "recommended equipment": lambda p, n: _equipment(n),
    "infobox monster": lambda p, n: _box(n, MONSTER_FIELD),
    "dropsline": _line("Drop"), "dropslinereward": _line("Reward"), "dropslineskill": _line("Drop"), "dropslineclue": lambda p, n: _line("Drop")(["Clue scroll (" + n.pop("type", "") + ")"], n),
    "storeline": _line("Sells"), "locline": _line("Place"), "objectlocline": _line("Place"), "itemspawnline": _line("Item spawn"),
    "costline": _line("Cost"),
    "multi infobox": lambda p, n: _boxes(n), "switch infobox": lambda p, n: _boxes(n), "mmgtable": lambda p, n: _money(n),
    "instance": lambda p, n: f"\nIf you die here, {n['irs']} keeps your items" + (f" for {n['cost']} coins" if n.get("cost") else "") + ".\n" if n.get("irs") else "",
    "gemdroptable": lambda p, n: "\nDrop: gem drop table\n", "herbdroplines": lambda p, n: "\nDrop: herbs\n",
    "storetablehead": lambda p, n: "",
}


def _template(match: re.Match[str]) -> str:
    name, places, named = _args(match.group(1))
    if name.startswith("#"):
        return _sum(match.group(1).split(":", 1)[-1].strip()) if name.startswith("#expr") else (places[0] if places else "")
    if name in DROP or name.startswith("cite") or (not places and not named):
        return ""
    if name in RENDER:
        return RENDER[name](places, named)
    if named and (name.startswith(("infobox", "quest", "mmg", "recipe", "switch", "multi", "infotable")) or len(named) > 2):
        return _box(named, {}) + "\n".join(p for p in places if p)
    return " ".join([*places, *(v for v in named.values() if len(v) > 3)])


def _table(code: str) -> str:
    """Each row becomes one line. With a header row, each cell gets the name of its column."""
    header: list[str] = []
    lines = []
    for row in re.split(r"\n\s*\|-[^\n]*", code):
        cells, is_header = [], True
        for line in re.split(r"\n(?=\s*[|!])", row):
            line = line.strip()
            if line[:2] == "|+":
                lines.append(line[2:].strip())
                continue
            if line[:1] not in ("|", "!"):
                continue
            is_header &= line[0] == "!"
            for cell in re.split(r"\|\||!!", line[1:]):
                first, sign, rest = cell.partition("|")  # style="..." | text
                cells.append(" ".join((rest if sign and "=" in first else cell).split()))
        if not any(cells):
            continue
        if is_header and len(cells) > 1:
            header = cells
        elif len(header) == len(cells) and len(cells) <= 10:
            lines.append("; ".join(f"{h}: {c}" if h else c for h, c in zip(header, cells) if c.strip(" |" + GAP) and h.lower() not in ("image", "icon")))
        else:
            lines.append(" / ".join(c for c in cells if c))
    return "\n" + "\n".join(lines) + "\n"


def _find(code: str, name: str) -> str:
    """The code of one template on a page, with everything that is in it."""
    start = code.find("{{" + name)
    depth, at = 0, start
    while 0 <= at < len(code):
        if code.startswith("{{", at):
            depth, at = depth + 1, at + 2
        elif code.startswith("}}", at):
            depth, at = depth - 1, at + 2
            if depth == 0:
                return code[start:at]
        else:
            at += 1
    return ""


def plain(code: str, page: Callable[[str], str | None] = lambda _t: None) -> str:
    """`page` gives the code of a different page, for a page that shows a part of it with {{:Name}}."""
    code = re.sub(r"\{\{:([^{}|]+)\}\}", lambda m: "\n" + (page(m.group(1).strip()) or "") + "\n", code)
    # A quick guide shows the requirements that are on the page of the quest.
    code = re.sub(r"\{\{Quest details page\|([^{}|]+)[^{}]*\}\}", lambda m: _find(page(m.group(1).strip()) or "", "Quest details"), code)
    code = re.sub(r"<!--.*?-->|<ref[^>/]*/>|<(ref|gallery|math|score|noinclude|syntaxhighlight)\b[^>]*>.*?</\1>", "", code, flags=re.S | re.I)
    code = re.sub(r"</?(nowiki|section)[^>]*>", "", code, flags=re.I)
    # Pictures can have links in their text, so remove the links first.
    code = re.sub(r"\[\[(?!(?:File|Image|Category):)([^\[\]|]*)\|?([^\[\]]*)\]\]", lambda m: (m.group(2) or m.group(1).lstrip(":")).replace("|", GAP), code, flags=re.I)
    code = re.sub(r"\[\[[^\[\]]*\]\]", "", code)
    code = re.sub(r"\[https?://[^\s\]]+ ?([^\]]*)\]", r"\1", code)
    code = re.sub(r"https?://[^\s|\]}<]+", "", code)
    code = re.sub(r"^\s*:*\{\|(?!\}\})", TABLE, code, flags=re.M)
    code = re.sub(r"^\s*\|\}(?!\})", TABLE_END, code, flags=re.M)
    for _ in range(40):
        # From the inside to the outside. Text of a template must not look like a separator for the next one.
        code, count = re.subn(r"\{\{((?:[^{}]|\{(?!\{)|\}(?!\}))*)\}\}", lambda m: _template(m).replace("|", GAP), code)
        if not count:
            break
    while (new := re.sub(TABLE + "([^" + TABLE + TABLE_END + "]*)" + TABLE_END, lambda m: _table(m.group(1)), code)) != code:
        code = new
    code = re.sub(r"<br\s*/?>|<li>|</p>", "\n" if "\n*" in code else " ", code, flags=re.I)
    code = re.sub(r"<[^<>\n]{1,200}>", "", code)
    code = re.sub(r"'{2,5}|__[A-Z]+__", "", code)
    code = html.unescape(code).replace(GAP, "|").replace("\u00a0", " ")
    code = re.sub("[" + TABLE + TABLE_END + "]|\\{\\{|\\}\\}", "", code)
    code = re.sub(r"</?tabber>|^\|-\|", "", code, flags=re.M | re.I)
    lines = []
    for line in code.split("\n"):
        sign = re.match(r"\s*([*#:;]+)\s*", line)
        text = re.sub(r"[ \t]+", " ", line[sign.end():] if sign else line).strip()
        # A line below another line stays below it: the answers of a quiz are one step of a quest.
        lines.append((("  - " if len(sign.group(1)) > 1 else "- ") + text).rstrip() if sign else text)
    return "\n".join(line for line in lines if line.strip(" -"))


# Sections without use for a question of a player.
SKIP_HEADING = re.compile(r"(changes|gallery.*|references|footnotes|notes and references|trivia|external links|sources|sound effects|music|money making|official worlds|collection log|treasure trails|combat achievements|update history|gallery \(historical\))$", re.I)


def sections(code: str, page: Callable[[str], str | None] = lambda _t: None) -> list[Part]:
    """The text of each heading. "Fight overview > Acid" is the heading of a part inside a part."""
    code = re.sub(r"<!--.*?-->", "", code, flags=re.S)
    # A heading can be inside a template, so divide the page after the templates are gone.
    code = re.sub(r"^(={2,6})\s*(.*?)\s*\1\s*$", lambda m: f"\n{HEADING}{len(m.group(1))}{HEADING}{m.group(2)}{HEADING}\n", code, flags=re.M)
    pieces = re.split(f"{HEADING}(\\d){HEADING}(.*?){HEADING}", plain(code, page))
    result = [Part("", pieces[0].strip())]
    path: list[tuple[int, str]] = []
    skip = 9
    for sign, name, text in zip(pieces[1::3], pieces[2::3], pieces[3::3]):
        level = int(sign)
        path = [p for p in path if p[0] < level] + [(level, name.strip())]
        if level <= skip:
            skip = level if SKIP_HEADING.match(path[-1][1]) else 9
        if skip == 9:
            result.append(Part(" > ".join(p[1] for p in path), text.strip()))
    # A very short part says nothing, except if it is all that the page has to say at its start.
    return [part for part in result if len(part.text) > 20 or (part.text and not part.heading)]
