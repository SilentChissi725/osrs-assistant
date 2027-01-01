"""Talks to the language model server (llama.cpp)."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, AsyncIterator

from aiohttp import ClientError, ClientSession, ClientTimeout


class ModelProblem(Exception):
    """The text is for the player."""


class LlamaServer:
    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")

    async def _chat(self, body: dict[str, Any]) -> AsyncIterator[str]:
        """The text so far, each time that the model adds something."""
        text = ""
        try:
            async with ClientSession(timeout=ClientTimeout(total=150)) as client:
                async with client.post(f"{self.url}/v1/chat/completions", json={**body, "stream": True}) as answer:
                    if answer.status == 503:
                        raise ModelProblem("The language model is still starting. Try again in a minute.")
                    if answer.status != 200:
                        print(f"The model server answered with code {answer.status}: {(await answer.text())[:300]}", flush=True)
                        raise ModelProblem("The language model could not work with this question. Try to ask it shorter.")
                    async for line in answer.content:
                        if not line.startswith(b"data: {"):
                            continue
                        data = json.loads(line[6:])
                        if "error" in data:
                            print("The model server stopped in the middle of a text", flush=True)
                            raise ModelProblem("The language model stopped in the middle of the answer. Try again.")
                        if added := ((data.get("choices") or [{}])[0].get("delta") or {}).get("content"):
                            text += added
                            yield text
        except (ClientError, asyncio.TimeoutError, OSError):
            raise ModelProblem("The language model does not answer. The graphics card is possibly used by the virtual machine now.") from None

    async def plan(self, messages: list[dict[str, str]], form: dict[str, Any]) -> str:
        text = ""
        async for text in self._chat({
            "messages": messages, "temperature": 0.1, "max_tokens": 500,
            "response_format": {"type": "json_schema", "json_schema": {"name": "plan", "schema": form}},
        }):
            pass
        return text

    async def answer(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        async for text in self._chat({"messages": messages, "temperature": 0.3, "max_tokens": 800}):
            yield re.sub(r"<think>.*?(?:</think>|$)|<\|?[\w/]+\|?>", "", text, flags=re.S)
