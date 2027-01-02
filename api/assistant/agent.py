"""Answers a question the way a person would: understand it, look things up, look again if something is missing, then answer.

The language model makes all decisions. The code only gives it the results, and stops it after some rounds.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Protocol

from .language import language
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

Two kinds of facts. Never mix them:
- What the player HAS: the lines "Player", "Levels" and "Money", and the results about his gear, items, quests and kills.
- What something NEEDS or what others recommend: the wiki pages. A level on a wiki page is never the level of the player.
- Our program adds marks in [ ] to the wiki pages: "84 Magic [TOO HIGH: the player has 80]", "[quest NOT finished by the player]". Then the player can NOT do this yet. Say what is missing, or choose something else.

How you answer:
- Answer exactly the question, first sentence first. Then only what helps the player with it. Natural language, like a friend who knows the game well.
- If he asks which one, what next or what first: choose ONE, say it in the first sentence with the reason, and then at most three others. For a yes or no question, start with yes or no.
- Use names, numbers and tips only from the results or the player data. If they do not have the answer, say what you do not know. Never invent an item, a number, a reason or a requirement.
- For gear: name the "USE" item for each slot and explain special effects that matter here. Then prayer, potions and food from the results. Then the best one or two upgrades, clearly as things that he does not have. For "what should I upgrade" use only the items from upgrades and weapons. A weapon is often the larger step. Name ONE upgrade to buy first and say why, then at most three others. Say how much better it is, and do not praise a SMALL gain. Accuracy for slash helps only slash weapons. Never say that he can afford something if its price is not in the results.
- For a quest: say first if the player can do it now. Then what is missing, in the order to do it. If the quest is finished, say so and do not list requirements, except if he asks for them. For items: one line "**You have:** a, b, c", then "**Still to get:**" as a list with the amounts and prices from the results, then what he must check himself. Copy all items, leave none out. 
- For the steps of a quest, never write "You have" or "Still to get": these are only for the item lists of quest_check. Write "**Bring:** ..." for a line with BRING. Write the steps from the results as a list with "- ", without step numbers, and without the steps before. Lines below a step belong to it, for example the answers of a quiz: write them below it. Write the talk options as they are in the results ("choose 1, 2, 2"). If he has missing items, name them in one line at the start of the quest only. If the results say ASK, ask him what he did last. Only after steps of a quest, end with "Tell me when that is done."
- Do not repeat what you wrote before in this conversation, for example the list of items. He can read it above.
- If you recommend one of many things, give a reason from the results, for example what it opens or how long it takes. The word "Experienced" is a difficulty, not experience points.
- Respect each limit in the question, for example "no melee" or "cheap".
- If something is in the Wilderness, warn that other players can kill him there.
- Do not say that the player is a member. Do not repeat what he knows already.
- More than 4 things: write them as a list, each line starts with "- ". Less than 5 things: a sentence.
- Short: 2 to 5 sentences for a simple question, at most 1200 characters for a setup or a plan. You can use **bold** for names. No tables, no headings, no links.
- If an item, boss or quest of the question does not exist in the results, say this first. Do not answer about a different one as if he asked for it.
- Use the language that the last order says. Names of the game stay in English."""

# The fixed text is at the start, in the system message. The model server keeps it, so it reads only the new text.
SYSTEM += """

Lookups. When you get the order PLAN, write only JSON and no answer:
{"meaning": "<short: what the player wants, with the correct names of the game>", "lookups": [{"tool": "<name>", ...}]}
""" + GUIDE + """
Use 1 to 4 lookups. Do them together if you know already what you need. If the message continues the conversation, use the conversation to understand it. If the message needs no facts, for example a greeting, use an empty list."""

PLAN = "PLAN: write the JSON with your lookups for this message."

MORE = """

Look at the results. Is something important missing to give this player a good answer? Then give more lookups as JSON, not the same ones again: {"lookups": [...]}. If you have enough, give an empty list."""

ANSWER = "\n\nNow write the answer for the player. Use the results and the player data. Do not talk about lookups, results or JSON."

_LOOKUPS = {"type": "array", "maxItems": LOOKUPS, "items": {"anyOf": FORMS}}
FORM = {"type": "object", "properties": {"meaning": {"type": "string", "maxLength": 200}, "lookups": _LOOKUPS}, "required": ["meaning", "lookups"], "additionalProperties": False}
# Only the lookups: the model is faster if it does not explain the question again.
MORE_FORM = {"type": "object", "properties": {"lookups": _LOOKUPS}, "required": ["lookups"], "additionalProperties": False}


class Model(Protocol):
    async def plan(self, messages: list[dict[str, str]], form: dict[str, Any]) -> str: ...
    def answer(self, messages: list[dict[str, str]]) -> AsyncIterator[str]: ...


def _calls(text: str) -> tuple[str, list[dict[str, Any]]]:
    """The model server forces the form. But if the text was cut, use nothing of it."""
    try:
        plan = json.loads(text)
        return str(plan.get("meaning", "")), [c for c in plan["lookups"] if isinstance(c, dict) and "tool" in c][:LOOKUPS]
    except (ValueError, KeyError, TypeError, AttributeError):
        return "", []


async def ask(model: Model, tools: Tools, player: Player | None, question: str, history: list[tuple[str, str]],
              pages: list[str] | None = None, doing: str = "") -> AsyncIterator[dict[str, Any]]:
    """Gives steps while it works ({"step": text}), then the growing text ({"text": ...}), and at the end {"answer": text, "sources": [...]}.

    `pages`: wiki pages that it read earlier in this conversation. "What is the next step?" needs the same page again.
    `doing`: the quest that the player does now with our help.
    """
    card = player.card() if player else "Player data: no account is linked. Give general advice, and say that /register makes it personal."
    today = datetime.now(timezone.utc).strftime("%d %B %Y")
    messages = [{"role": "system", "content": SYSTEM}]
    for before, reply in history:
        messages += [{"role": "user", "content": before}, {"role": "assistant", "content": reply}]
    before = f"Wiki pages from earlier in this conversation: {', '.join(pages)}\n" if pages else ""
    if doing:
        before += f"The player does this quest now, with your steps: {doing}. \"What now\", \"done\" and \"while I wait\" are about it: use quest_steps.\n"
    if nicknames := tools.meant(question):
        before += "Names in the message, from the wiki: " + "; ".join(f"{short} = {name}" for short, name in nicknames.items()) + "\n"
    ask_text = f"{card}\nToday: {today}\n{before}\nMessage of the player:\n{question}\n\n"
    messages.append({"role": "user", "content": ask_text + PLAN})
    order = f" Write the full answer in {language(question, [q for q, _ in history])}."
    done: set[str] = set()
    size = min(12_000, sum(len(a) + len(b) for a, b in history))
    for number in range(ROUNDS):
        text = await model.plan(messages, FORM if number == 0 else MORE_FORM)
        meaning, calls = _calls(text)
        if number == 0:
            better = tools.complete(calls, f"{question} . {meaning}")
            if better != calls:
                calls = better
                text = json.dumps({"meaning": meaning, "lookups": calls}, ensure_ascii=False)
        yield {"plan": meaning or "-", "lookups": calls}
        fresh = [call for call in calls if json.dumps(call, sort_keys=True).lower() not in done]
        messages.append({"role": "assistant", "content": text if calls or meaning else '{"lookups": []}'})
        if not fresh or size >= MAX_RESULTS:
            messages.append({"role": "user", "content": ANSWER.strip() + order})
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
        messages.append({"role": "user", "content": "Results:\n\n" + "\n\n".join(results) + (ANSWER + order if last else MORE)})
        if last:
            break
    yield {"step": "Writing the answer"}
    reply = ""
    async for reply in model.answer(messages):
        yield {"text": reply}
    reply = reply.strip()
    if reply and (more := tools.quests.forgotten(reply)):
        reply += "\n\n" + more
    yield {"answer": reply or "I could not find an answer. Try to ask it in a different way.", "sources": sources(tools.pages, tools.read, reply)}


def sources(pages: dict[str, str], read: list[str], reply: str) -> list[dict[str, str]]:
    """The pages that the model opened, and pages from a search if the answer names them. A search also finds pages that do not fit."""
    low = reply.lower()

    def named(title: str) -> bool:
        base = title.removeprefix("Money making guide/").split("/")[0].split(" (")[0].lower()
        return len(base) > 4 and bool(re.search(rf"(?<!\w){re.escape(base)}(?!\w)", low))  # "Dragon Slayer I" is not in "Dragon Slayer II"

    chosen = [t for t in [*read, *(p for p in pages if p not in read)] if named(t)] or read
    return [{"title": title, "link": pages[title]} for title in (chosen or list(pages)[:1])[:3]]
