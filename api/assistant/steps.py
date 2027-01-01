"""The steps of a quest from its quick guide, from the place where the player is.

The plugin says only "not started", "started" or "finished". So the assistant keeps which steps it gave last, and the
player says what he did. Code selects the next steps. The language model only writes them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ENOUGH = 3  # steps in one answer. After these, a section can end the answer.
MOST = 5
MAX_TEXT = 2_200
# Words that are in many steps and do not show the place.
COMMON = set("the a an to of and in on at with from for you your it its is are i im ive id my me he him she her they them that thats this those then now just did done do have has had was were "
             "talk talked talking speak spoke speaking say said go went going gone get got getting take took taken use used using back into some all one already finished finish complete completed next "
             "step steps what whats how after before up out so ok okay yes yep first part everything again continue ready".split())
NOTE = re.compile(r"(?i)items? (?:required|needed|recommended)|recommended|note:|optional|always have|bring ")

WAITING = re.compile(r"(?i)\b(?:while|meanwhile|meantime|waiting|wait)\b")
TIME = re.compile(r"(?i)(?:takes?|wait|after) (?:about |around |approximately |up to )?(\d+(?:-\d+)? (?:minutes?|hours?))")
PROBLEM = re.compile(r"(?i)\b(?:cant|can't|can’t|cannot|couldnt|couldn't|where|how|stuck|lost|not working|doesnt|doesn't|dont|don't|wont|won't|which|why|help)\b")


@dataclass
class Step:
    section: str
    text: str
    below: list[str] = field(default_factory=list)  # answers of a quiz, tips

    @property
    def work(self) -> bool:
        """Something to do, and not only a list of items."""
        return not NOTE.match(self.text)


@dataclass
class Place:
    """The steps that the player got last, first and last number from 0."""

    first: int
    last: int
    when: float = 0.0


def _words(text: str) -> set[str]:
    found = set()
    for word in re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("’", "")):
        if word not in COMMON:
            found.add(re.sub(r"(?:ing|ed|es|s)$", "", word) if len(word) > 4 else word)
    return found


def read_steps(parts: list[tuple[str, str]]) -> list[Step]:
    """The walkthrough only. The list of requirements and the rewards are not steps."""
    steps: list[Step] = []
    headings = any(heading for heading, _ in parts)
    for heading, text in parts:
        if headings and not heading:
            continue  # the text above the first heading
        section = heading.split(" > ")[-1]
        if re.match(r"(?i)details|rewards?|required for|transcript|trivia|changes|gallery|references|see also|notes?$", heading.split(" > ")[0]):
            continue
        for line in text.split("\n"):
            if not (words := line.strip("-* ").strip()):
                continue
            if line.startswith("  - ") and steps and steps[-1].section == section:
                steps[-1].below.append(words)
            else:
                steps.append(Step(section, words))
    return steps


def place(steps: list[Step], last: str, given: Place | None = None) -> int | None:
    """The step that the player describes. Rare words count more: many steps have "Queen Ellamaria"."""
    wish = _words(last)
    if not wish:
        return None
    # Without the talk options: "Do you have any orchid seeds?" is not yet the step where he gets them.
    lines = [_words(re.sub(r"\(chat: .*?\)(?=\s|$|\.)", "", " ".join((step.text, *step.below)))) for step in steps]
    sections = [_words(step.section) for step in steps]
    often = {word: sum(word in line for line in lines) for word in wish}
    best, score = None, 0.0
    for n, line in enumerate(lines):
        if not steps[n].work:
            continue  # a list of items is not something that he did
        value = sum(1 / often[word] ** 0.5 for word in wish & line) + sum(0.3 for word in wish & sections[n])
        if not value:
            continue
        # The step must fit, and not only have one of many words. A long step has each word by chance.
        inside = given is not None and given.first <= n <= given.last
        if not inside:
            value -= 0.01 * min(len(line), 40)
        if given:
            # He speaks most likely about the steps that he got, and not about earlier ones. If two of them fit, the first one.
            value += 0.3 if inside else -0.2 if n < given.first else 0
        if value > score:
            best, score = n, value
    if best is None:
        return None
    hits = wish & (lines[best] | sections[best])
    # "I planted the marigolds": one word is sufficient if the quest has it in one section only.
    clear = any(len({steps[n].section for n, line in enumerate(lines) if word in line}) == 1 for word in hits)
    inside = given is not None and given.first <= best <= given.last
    return best if inside or clear or len(hits) >= min(2, len(wish)) else None


def _talk(text: str) -> str:
    """ "(chat: 1 Yes. | 2 No.)" in words that nobody can mix up with the number of a step."""
    def options(match: re.Match[str]) -> str:
        found = [re.sub(r"^(\d)(?=[^\d\s])", r"\1 ", option.strip()) for option in match.group(1).split(" | ") if option.strip()]
        numbers = [m.group(1) if (m := re.match(r"(\d)\b", option)) else option for option in found]
        if len(found) < 3 or not all(number.isdigit() for number in numbers):
            return "(talk options: " + ", then ".join(f'"{option}"' for option in found) + ")"
        return f'(talk options in this order: {", ".join(numbers)}. The first one is "{found[0][1:].strip()}")'

    return re.sub(r"\(chat: (.*?)\)(?=\s|$|\.)", options, text)


def part(steps: list[Step], start: int) -> tuple[str, int]:
    """The next steps as text, and the number of the last one."""
    lines: list[str] = []
    size = work = 0
    last = start
    for n in range(start, len(steps)):
        step = steps[n]
        new = n == start or step.section != steps[n - 1].section
        if n > start and (work >= MOST or (new and work >= ENOUGH) or size > MAX_TEXT):
            break
        if new and step.section:
            lines.append(f"[{step.section}]")
        line = _talk(step.text)
        if not step.work:
            # "Items required" looked like a list of what the player has.
            line = re.sub(r"(?i)^items? (?:required|needed)(?: for this (?:part|section))?:?\s*", "BRING for this part: ", line)
            line = re.sub(r"(?i)^always have on you:?\s*", "BRING all the time: ", line)
        text = [f"- {line}", *(f"  - {_talk(line)}" for line in step.below)]
        lines += text
        size += sum(map(len, text))
        work += step.work
        last = n
    return "\n".join(lines), last


def next_steps(name: str, steps: list[Step], state: str | None, last: str, given: Place | None, absent: list[str] | None = None) -> tuple[str, Place | None]:
    """The text for the model, and the steps that the player gets now. `absent`: items of the quest that his data does not have."""
    sections = list(dict.fromkeys(step.section for step in steps if step.section))
    overview = "All sections in order: " + "; ".join(sections)
    # "I talked to Lyra and planted the onions": the last one of these counts. "but I can't find Kragen" is not done.
    clauses = [c for c in re.split(r"\b(?:and|then|but|now)\b|[,.;?!\n]", last) if _words(c)]
    did = [c for c in clauses if not PROBLEM.search(c)]
    wait = given and WAITING.search(last) and next((n for n in range(given.last, given.first - 1, -1) if TIME.search(steps[n].text)), None)
    if wait is not None and wait is not False and (after := next((n for n in range(wait, len(steps)) if steps[n].section != steps[wait].section), None)):
        text, end = part(steps, after)
        return (f"{name}. The player waits for this: {steps[wait].text[:160]}\nThese steps come after it. He can try them while he waits:\n{text}\n"
                f"Say also that he must come back later for the rest of \"{steps[wait].section}\"."), Place(after, end)
    if clauses and not did and (stuck := place(steps, last, given)) is not None:
        return (f"{name}. The player has a PROBLEM with this step, it is not done yet: [{steps[stuck].section}] {_talk(steps[stuck].text)}\n"
                + "\n".join(f"  - {_talk(line)}" for line in steps[stuck].below)
                + f'\nIf this does not answer his question, use read_page with the page "{name}" and the name of the place or person as "about".'), given
    inside = [n for c in did if given and (n := place(steps, c, given)) is not None and given.first <= n <= given.last]
    found = max(inside) if inside else place(steps, " ".join(did), given)
    if found is not None:
        start, why = found + 1, f"The player did this: {steps[found].text[:160]}"
    elif given and not _words(last):
        start, why = given.last + 1, "The player did all steps that you gave him before."
    elif not last.strip() and state != "IN_PROGRESS" or not _words(last) and state == "NOT_STARTED":
        start, why = 0, "From the start."
    else:
        known = f'No step fits "{last[:100]}".' if last.strip() else "The player started this quest, but his data does not say how far he is."
        before = f"\nThe steps that you gave him before:\n{part(steps, given.first)[0]}" if given else ""
        return f"{name}. {known} ASK him what he did last, and give him the sections so that he can choose.\n{overview}{before}", given
    if start >= len(steps):
        return f"{name}. {why} That was the last step: the quest is finished after it.", Place(len(steps) - 1, len(steps) - 1)
    text, end = part(steps, start)
    extra = ""
    needed = " ".join(" ".join((s.text, *s.below)) for s in steps[start:end + 1]).lower()
    if lacks := [item for item in absent or [] if item.lower().rstrip("s") in needed]:
        extra += f"\nHis data does not have: {', '.join(lacks)}. Ask him to check this."
    if (time := TIME.search(text)) and end + 1 < len(steps):
        extra += f"\nSomething here takes {time.group(1)}. Tell him that he can ask \"what can I do while I wait\"."
    return (f"{name}, {round(100 * start / len(steps))}% done. {why}\nNEXT STEPS. Give him all of these, in this order, and no other steps:\n{text}\n"
            f"Sections after this: {'; '.join(s for s in sections if s not in [x.section for x in steps[:end + 1]]) or 'none'}{extra}"), Place(start, end)
