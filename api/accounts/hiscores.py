"""Boss kills, raid clears and clues from the official hiscores. The plugin does not have them.

This sends the name of the player to Jagex. Thus it happens only when the player asks something that
needs it, and not more than one time each day for each account.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

URL = "https://secure.runescape.com/m=hiscore_oldschool/index_lite.json"
MAX_SIZE = 200_000

# Points and ranks, not kills. Everything else is a boss or a raid, so a new boss needs no change here.
NOT_KILLS = ("Grid Points", "League Points", "Deadman Points", "Bounty Hunter", "LMS - Rank", "PvP Arena - Rank",
             "Soul Wars Zeal", "Colosseum Glory")
CLUES = "Clue Scrolls ("
OTHER = {"Rifts closed": "rifts", "Collections Logged": "collections"}


class NoAnswer(Exception):
    """The hiscores do not answer now. A later try can work."""


def read(text: str) -> dict[str, Any]:
    """Keeps only what the assistant uses. A score can be there without a rank: rank -1 is not "no kills"."""
    try:
        activities = [(a["name"], a["score"]) for a in json.loads(text)["activities"]]
    except (ValueError, KeyError, TypeError):
        raise NoAnswer("the hiscores have an unknown format") from None
    result: dict[str, Any] = {"kills": {}, "clues": {}, "rifts": 0, "collections": 0}
    for name, score in activities:
        if not isinstance(name, str) or not isinstance(score, int) or score <= 0 or name.startswith(NOT_KILLS):
            continue
        if name in OTHER:
            result[OTHER[name]] = score
        elif name.startswith(CLUES):
            result["clues"][name[len(CLUES):-1]] = score
        else:
            result["kills"][name] = score
    return result


async def fetch(rsn: str, url: str = URL) -> dict[str, Any] | None:
    """None: the player is not on the hiscores."""
    agent = {"User-Agent": "osrs-assistant (private Discord bot; github.com/SilentChissi725/osrs-assistant)"}
    try:
        async with ClientSession(timeout=ClientTimeout(total=15), headers=agent) as client:
            async with client.get(url, params={"player": rsn}, allow_redirects=False) as answer:
                if answer.status == 404:
                    return None
                if answer.status != 200:
                    raise NoAnswer(f"the hiscores answered with code {answer.status}")
                body = await answer.content.read(MAX_SIZE)
                while more := await answer.content.read(MAX_SIZE):
                    body += more
                    if len(body) > MAX_SIZE:
                        raise NoAnswer("the answer of the hiscores is too large")
    except (ClientError, asyncio.TimeoutError, OSError):
        raise NoAnswer("the hiscores do not answer") from None
    return read(body.decode("utf-8", "replace"))
