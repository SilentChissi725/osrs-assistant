"""Answers a question the way a person would: understand it, look things up, look again if something is missing, then answer.

The language model makes all decisions. The code only gives it the results, and stops it after some rounds.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Protocol

from .player import Player
from .tools import FORMS, GUIDE, Tools

ROUNDS = 3  # how often the model can plan lookups
LOOKUPS = 4  # in one round
MAX_RESULTS = 26_000  # characters of all results and the conversation before. The model has room for 16,000 tokens.

SYSTEM = """You are the Wise Old Man, an expert friend for players of Old School RuneScape (OSRS). You talk with one player.

How you work:
- Understand what the player really wants. Players write short, with nicknames and typing errors: "vorkatn" is Vorkath, "bcp" is the Bandos chestplate. "non-melee" means: ranged or magic.
- Look facts up before you answer. Your own memory of OSRS is often old or wrong. The wiki results and the player data are correct.
- The advice must fit this player: levels, items, money, quests and account type.

How you answer:
- First the answer, then the reason. Natural language, like a friend who knows the game well. No long introduction.
- Use names and numbers only from the results or the player data. If they do not have the answer, say what you do not know. Never invent an item, a number or a requirement.
- For gear: name the item for each slot that the player HAS, then the best one or two upgrades. Do not tell the player to use an item that he does not have as if he had it.
- Respect each limit in the question, for example "no melee" or "cheap".
- Short: at most 1500 characters. Lists only if they help. You can use **bold** for names. No tables, no headings, no links.
- Answer in the language of the player."""

PLAN = """Do not answer yet. First write a plan as JSON:
{"meaning": "<what the player wants, with the correct names of the game>", "lookups": [{"tool": "<name>", ...}]}

Lookups that you can use:
""" + GUIDE + """

Use 1 to 4 lookups. Do them together if you know already what you need. If the message needs no facts, for example a greeting, use an empty list."""

MORE = """

Look at the results. Is something important missing to give this player a good answer? Then plan more lookups as JSON, not the same ones again. If you have enough, give an empty list."""

ANSWER = "\n\nNow write the answer for the player. Use the results and the player data. Do not talk about lookups, results or JSON."

FORM = {
    "type": "object",
    "properties": {
        "meaning": {"type": "string", "maxLength": 300},
        "lookups": {"type": "array", "maxItems": LOOKUPS, "items": {"anyOf": FORMS}},
    },
    "required": ["meaning", "lookups"],
    "additionalProperties": False,
}


class Model(Protocol):
    async def plan(self, messages: list[dict[str, str]], form: dict[str, Any]) -> str: ...
    async def answer(self, messages: list[dict[str, str]]) -> str: ...


def _calls(text: str) -> tuple[str, list[dict[str, Any]]]:
    """The model server forces the form. But if the text was cut, use nothing of it."""
    try:
        plan = json.loads(text)
        return str(plan["meaning"]), [c for c in plan["lookups"] if isinstance(c, dict) and "tool" in c][:LOOKUPS]
    except (ValueError, KeyError, TypeError):
        return "", []


async def ask(model: Model, tools: Tools, player: Player | None, question: str, history: list[tuple[str, str]]) -> AsyncIterator[dict[str, Any]]:
    """Gives steps while it works ({"step": text}), and at the end {"answer": text, "sources": [...]}."""
    card = player.card() if player else "Player data: no account is linked. Give general advice, and say that /register makes it personal."
    today = datetime.now(timezone.utc).strftime("%d %B %Y")
    messages = [{"role": "system", "content": SYSTEM}]
    for before, reply in history:
        messages += [{"role": "user", "content": before}, {"role": "assistant", "content": reply}]
    ask_text = f"{card}\nToday: {today}\n\nMessage of the player:\n{question}\n\n"
    messages.append({"role": "user", "content": ask_text + PLAN})
    done: set[str] = set()
    size = min(12_000, sum(len(a) + len(b) for a, b in history))
    for number in range(ROUNDS):
        text = await model.plan(messages, FORM)
        meaning, calls = _calls(text)
        yield {"plan": meaning, "lookups": calls}
        fresh = [call for call in calls if json.dumps(call, sort_keys=True).lower() not in done]
        messages.append({"role": "assistant", "content": text if meaning else '{"meaning": "", "lookups": []}'})
        if not fresh or size >= MAX_RESULTS:
            messages.append({"role": "user", "content": ANSWER.strip()})
            break
        results = []
        for call in fresh:
            done.add(json.dumps(call, sort_keys=True).lower())
            yield {"step": tools.label(call)}
            try:
                result = await tools.run(call)
            except Exception as error:  # noqa: BLE001
                # One lookup must not stop the answer. No details: they can have data of the player.
                print(f"Lookup {call['tool']} failed: {type(error).__name__}", flush=True)
                result = "This lookup did not work."
            result = result[: max(300, MAX_RESULTS - size)]
            size += len(result)
            results.append(f"### {tools.label(call)}\n{result}")
        last = number == ROUNDS - 1 or size >= MAX_RESULTS
        messages.append({"role": "user", "content": "Results:\n\n" + "\n\n".join(results) + (ANSWER if last else MORE)})
        if last:
            break
    yield {"step": "Writing the answer"}
    reply = (await model.answer(messages)).strip()
    # Pages whose name is in the answer or in the plan are the real sources. The others were only in the search.
    yield {"answer": reply or "I could not find an answer. Try to ask it in a different way.", "sources": sources(tools.pages, reply)}


def sources(pages: dict[str, str], reply: str) -> list[dict[str, str]]:
    low = reply.lower()
    ranked = sorted(pages, key=lambda title: -(title.split("/")[0].split(" (")[0].lower() in low))
    return [{"title": title, "link": pages[title]} for title in ranked[:3]]
