"""Talks to the language model server (llama.cpp)."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout


class ModelProblem(Exception):
    """The text is for the player."""


class LlamaServer:
    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")

    async def _chat(self, body: dict[str, Any]) -> str:
        try:
            async with ClientSession(timeout=ClientTimeout(total=150)) as client:
                async with client.post(f"{self.url}/v1/chat/completions", json=body) as answer:
                    if answer.status == 503:
                        raise ModelProblem("The language model is still starting. Try again in a minute.")
                    if answer.status != 200:
                        print(f"The model server answered with code {answer.status}: {(await answer.text())[:300]}", flush=True)
                        raise ModelProblem("The language model could not work with this question. Try to ask it shorter.")
                    data = await answer.json()
            return str(data["choices"][0]["message"].get("content") or "")
        except (ClientError, asyncio.TimeoutError, OSError):
            raise ModelProblem("The language model does not answer. The graphics card is possibly used by the virtual machine now.") from None

    async def plan(self, messages: list[dict[str, str]], form: dict[str, Any]) -> str:
        return await self._chat({
            "messages": messages, "temperature": 0.1, "max_tokens": 500,
            "response_format": {"type": "json_schema", "json_schema": {"name": "plan", "schema": form}},
        })

    async def answer(self, messages: list[dict[str, str]]) -> str:
        text = await self._chat({"messages": messages, "temperature": 0.4, "max_tokens": 900})
        return re.sub(r"<think>.*?</think>|<\|?[\w/]+\|?>", "", text, flags=re.S)
