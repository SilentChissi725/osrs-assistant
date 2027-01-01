"""The steps of a quest from its quick guide, from the place where the player is.

The plugin says only "not started", "started" or "finished". Where the player is in a quest comes from the conversation.
"""

from __future__ import annotations

import re

SHOWN = 10
MAX_TEXT = 3_500
# Words that are in many steps and do not show the place.
COMMON = set("the a an to of and in on at with from for you your it is are i my me he him she her them then now just did done have has was talk talked talking speak spoke speaking "
             "go went going get got take took use used using back into some all one already finished next step after before up out".split())


def _words(text: str) -> set[str]:
    found = set()
    for word in re.findall(r"[a-z0-9]+", text.lower().replace("'", "")):
        if word not in COMMON:
            found.add(re.sub(r"(?:ing|ed|es|s)$", "", word) if len(word) > 4 else word)
    return found


def read_steps(parts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """(section, step) for the walkthrough. The list of requirements and the rewards are not steps."""
    steps = []
    headings = any(heading for heading, _ in parts)
    for heading, text in parts:
        if headings and not heading:
            continue  # the text above the first heading
        section = heading.split(" > ")[-1]
        if re.match(r"(?i)details|rewards?|required for|transcript|trivia|changes|gallery|references|see also|notes?$", heading.split(" > ")[0]):
            continue
        for line in text.split("\n"):
            line = line.strip()
            if line.strip("-* "):
                steps.append((section, line.lstrip("-* ").strip()))
    return steps


def place(steps: list[tuple[str, str]], last: str) -> int | None:
    """The step that the player describes. Rare words count more: many steps have "Queen Ellamaria"."""
    wish = _words(last)
    if not wish:
        return None
    lines = [_words(text) for _, text in steps]
    sections = [_words(section) for section, _ in steps]
    often = {word: sum(word in line for line in lines) for word in wish}
    best, score = None, 0.0
    for n, line in enumerate(lines):
        if re.match(r"(?i)items? (?:required|needed|recommended)", steps[n][1]):
            continue  # a list, not something that he did
        value = sum(1 / often[word] ** 0.5 for word in wish & line) + sum(0.3 for word in wish & sections[n])
        # The step must fit, and not only have one of many words. A long step has each word by chance.
        value -= 0.01 * len(line)
        if value > score:
            best, score = n, value
    if best is None:
        return None
    hits = wish & (lines[best] | sections[best])
    # "I planted the marigolds": one word is sufficient if the quest has it in one section only.
    clear = any(len({steps[n][0] for n, line in enumerate(lines) if word in line}) == 1 for word in hits)
    return best if clear or len(hits) >= min(2, len(wish)) else None


def _write(steps: list[tuple[str, str]], start: int) -> str:
    lines, size, section = [], 0, None
    for n in range(start, min(len(steps), start + SHOWN)):
        if steps[n][0] != section:
            section = steps[n][0]
            lines.append(f"[{section}]")
        lines.append(f"{n + 1}. {steps[n][1]}")
        size += len(lines[-1])
        if size > MAX_TEXT:
            break
    return "\n".join(lines)


def next_steps(name: str, parts: list[tuple[str, str]], state: str | None, last: str) -> str:
    steps = read_steps(parts)
    if not steps:
        return f"The guide of {name} has no steps that I can read."
    total = len(steps)
    sections = list(dict.fromkeys(section for section, _ in steps))
    overview = "All sections in order: " + "; ".join(sections)
    found = place(steps, last) if last.strip() else None
    if found is not None:
        if found == total - 1:
            return f"{name}: that was the last step, number {total}. The quest is finished after it."
        return f"{name}, {total} steps. The player did step {found + 1}: {steps[found][1][:200]}\nNEXT steps, give him the first 1 to 4:\n{_write(steps, found + 1)}\n{overview}"
    if last.strip():
        return f'{name}, {total} steps. No step fits "{last[:100]}". ASK the player what he did last, and give him the sections so that he can choose.\n{overview}'
    if state == "IN_PROGRESS":
        return f"{name}, {total} steps. The player started this quest, but his data does not say how far he is. ASK him what he did last, and give him the sections so that he can choose.\n{overview}"
    return f"{name}, {total} steps. From the start, give him the first 1 to 4:\n{_write(steps, 0)}\n{overview}"
