"""The private web server of the assistant, for the Discord bot. It listens on 127.0.0.1 in the container only."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import aclosing
from typing import Any, AsyncIterator, Callable

from aiohttp import ClientError, ClientSession, ClientTimeout, web
from search.query import Box

from .agent import Model, ask
from .model import ModelProblem
from .player import Player, age
from .prices import Prices
from .tools import Tools

MEMORY_SECONDS = 15 * 60
MEMORY_TURNS = 3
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


class Assistant:
    def __init__(self, model: Model, wiki: Box, prices: Prices, accounts: Any, clock: Callable[[], float] = time.time) -> None:
        self.model, self.wiki, self.prices, self.accounts, self.clock = model, wiki, prices, accounts, clock
        self.memory: dict[str, tuple[float, list[tuple[str, str]]]] = {}
        self.turn = asyncio.Lock()  # The model works on one question at a time.

    def history(self, discord: str) -> list[tuple[str, str]]:
        last, turns = self.memory.get(discord, (0.0, []))
        return turns if self.clock() - last < MEMORY_SECONDS else []

    def forget(self, discord: str) -> None:
        self.memory.pop(discord, None)

    async def answer(self, discord: str, question: str) -> AsyncIterator[dict[str, Any]]:
        if self.turn.locked():
            yield {"step": "Another question is first. Yours is next"}
        async with self.turn:
            start = self.clock()
            player = await self.accounts.player(discord)
            tools = Tools(self.wiki.fresh(), player, self.prices, lambda: self.accounts.kills(discord))
            history = self.history(discord)
            async for event in ask(self.model, tools, player, question, history):
                if "answer" in event:
                    event["seconds"] = round(self.clock() - start, 1)
                    self.memory[discord] = (self.clock(), [*history, (question, event["answer"])][-MEMORY_TURNS:])
                    # Old conversations must not stay in memory.
                    self.memory = {who: m for who, m in self.memory.items() if self.clock() - m[0] < MEMORY_SECONDS}
                yield event


def app(assistant: Assistant) -> web.Application:
    async def question(request: web.Request) -> web.StreamResponse:
        """One line of JSON for each step, so that the player sees what happens."""
        body = await request.json()
        response = web.StreamResponse(headers={"Content-Type": "application/x-ndjson"})
        await response.prepare(request)

        async def send(event: dict[str, Any]) -> None:
            await response.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")

        try:
            # aclosing: if the bot goes away, the next question must not wait for this one.
            async with aclosing(assistant.answer(str(body["discord"]), str(body["question"])[:MAX_QUESTION])) as events:
                async for event in events:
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
