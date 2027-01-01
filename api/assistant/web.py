"""The private web server of the assistant, for the Discord bot. It listens on 127.0.0.1 in the container only."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable

from aiohttp import ClientError, ClientSession, ClientTimeout, web
from search.query import Box

from .agent import Model, ask
from .model import ModelProblem
from .player import Player, age
from .prices import Prices
from .steps import Place
from .tools import Tools

MEMORY_SECONDS = 30 * 60
# In a voice channel the conversation stays until the player leaves it. This is the limit if he forgets to leave.
VOICE_SECONDS = 6 * 3600
MEMORY_TURNS = 6
MEMORY_TEXT = 8_000  # characters. The model also needs room for the wiki pages.
MEMORY_PAGES = 5
# The steps of a quest stay longer than the conversation: some crops need 40 minutes, and a quest can take some days.
QUEST_SECONDS = 3 * 24 * 3600
STREAM_SECONDS = 0.5
MAX_QUESTION = 1000


class Accounts:
    """The account service, api/accounts. It is the only program that opens the database of the players."""

    def __init__(self, url: str) -> None:
        self.url = url

    async def _get(self, path: str, discord: str) -> tuple[int, Any]:
        async with ClientSession(timeout=ClientTimeout(total=20)) as client:
            async with client.get(self.url + path, params={"discord": discord}) as answer:
                return answer.status, await answer.json()

    async def player(self, discord: str) -> Player | None:
        try:
            status, body = await self._get("/player", discord)
        except (ClientError, asyncio.TimeoutError, OSError):
            return None
        return Player(body["rsn"], body["data"], body["taken"]) if status == 200 else None

    async def kills(self, discord: str) -> str:
        """Asks the official hiscores, at most one time each day. See api/accounts/hiscores.py."""
        try:
            status, body = await self._get("/kills", discord)
        except (ClientError, asyncio.TimeoutError, OSError):
            status, body = 0, {}
        if status != 200 or body.get("asked") is None:
            return "The boss kills are not known now."
        if not body["data"]:
            return "The player is not on the hiscores, so the boss kills are not known."
        kills = sorted(body["data"]["kills"].items(), key=lambda k: -k[1])
        level = lambda n: "beginner" if n < 5 else "learning" if n < 50 else "experienced"  # noqa: E731
        lines = [f"{name}: {count} ({level(count)})" for name, count in kills]
        return f"Boss kills and raids, {age(time.time() - body['asked'])}. A boss that is not here: never killed.\n" + ("\n".join(lines) or "No boss kills.")


@dataclass
class Talk:
    last: float = 0.0
    turns: list[tuple[str, str]] = field(default_factory=list)
    pages: list[str] = field(default_factory=list)


class Assistant:
    def __init__(self, model: Model, wiki: Box, prices: Prices, accounts: Any, clock: Callable[[], float] = time.time) -> None:
        self.model, self.wiki, self.prices, self.accounts, self.clock = model, wiki, prices, accounts, clock
        self.memory: dict[str, Talk] = {}  # only in memory, never in a file
        self.quests: dict[tuple[str, str], dict[str, Place]] = {}  # for each player and account
        self.turn = asyncio.Lock()  # The model works on one question at a time.

    def talk(self, discord: str, voice_since: float | None = None) -> Talk:
        """The conversation so far. `voice_since`: when the player came into the voice channel where he is now."""
        now = self.clock()
        self.memory = {who: t for who, t in self.memory.items() if now - t.last < VOICE_SECONDS}
        talk = self.memory.get(discord, Talk())
        same_visit = voice_since is not None and talk.last >= voice_since
        return talk if now - talk.last < MEMORY_SECONDS or same_visit else Talk()

    def forget(self, discord: str) -> None:
        self.memory.pop(discord, None)
        self.quests = {who: places for who, places in self.quests.items() if who[0] != discord}

    async def answer(self, discord: str, question: str, voice_since: float | None = None) -> AsyncIterator[dict[str, Any]]:
        if self.turn.locked():
            yield {"step": "Another question is first. Yours is next"}
        async with self.turn:
            start = self.clock()
            player = await self.accounts.player(discord)
            wiki = self.wiki.fresh()
            if not wiki:
                raise ModelProblem("I am preparing my wiki search, for example after an update. This takes about a minute. Try again soon.")
            tools = Tools(wiki, player, self.prices, lambda: self.accounts.kills(discord))
            talk = self.talk(discord, voice_since)
            who = (discord, player.rsn if player else "")
            tools.places = {name: p for name, p in self.quests.get(who, {}).items() if start - p.when < QUEST_SECONDS and not tools.quests.done(name)}
            doing = max(tools.places, key=lambda name: tools.places[name].when, default="")
            async for event in ask(self.model, tools, player, question, talk.turns, talk.pages, doing):
                if "answer" in event:
                    event["seconds"] = round(self.clock() - start, 1)
                    turns = [*talk.turns, (question, event["answer"])][-MEMORY_TURNS:]
                    while len(turns) > 1 and sum(len(a) + len(b) for a, b in turns) > MEMORY_TEXT:
                        turns.pop(0)
                    pages = list(dict.fromkeys([*tools.read, *talk.pages]))[:MEMORY_PAGES]
                    self.memory[discord] = Talk(self.clock(), turns, pages)
                    for now in tools.given.values():
                        now.when = self.clock()
                    self.quests[who] = {**tools.places, **tools.given}
                yield event


def app(assistant: Assistant) -> web.Application:
    async def question(request: web.Request) -> web.StreamResponse:
        """One line of JSON for each step, so that the player sees what happens."""
        body = await request.json()
        response = web.StreamResponse(headers={"Content-Type": "application/x-ndjson"})
        await response.prepare(request)

        async def send(event: dict[str, Any]) -> None:
            await response.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")

        shown = 0.0
        since = body.get("voice_since")
        try:
            # aclosing: if the bot goes away, the next question must not wait for this one.
            async with aclosing(assistant.answer(str(body["discord"]), str(body["question"])[:MAX_QUESTION], float(since) if since else None)) as events:
                async for event in events:
                    if "text" in event:
                        if time.monotonic() - shown < STREAM_SECONDS:
                            continue  # The model adds 26 words in a second. Discord cannot show that.
                        shown = time.monotonic()
                    if "plan" not in event:
                        await send(event)
        except ModelProblem as error:
            await send({"error": str(error)})
        except (ConnectionResetError, asyncio.CancelledError):
            raise
        except Exception as error:  # noqa: BLE001
            # No details: the question of a player can be in the message.
            print(f"A question failed: {type(error).__name__}", flush=True)
            await send({"error": "Something went wrong with this question. Try again."})
        await response.write_eof()
        return response

    async def forget(request: web.Request) -> web.Response:
        assistant.forget(str((await request.json())["discord"]))
        return web.json_response({"ok": True})

    result = web.Application()
    result.add_routes([web.post("/ask", question), web.post("/forget", forget)])
    return result
