"""Start with: python3 -m assistant"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from aiohttp import web
from search.query import Box

from .model import LlamaServer
from .prices import Prices
from .web import Accounts, Assistant, app


async def main() -> None:
    assistant = Assistant(
        LlamaServer(os.environ.get("LLM_URL") or "http://127.0.0.1:8080"),
        Box(Path(os.environ.get("WIKI_FOLDER", "/data/Wiki")) / "search.db"),
        Prices(Path(os.environ.get("PRICES_FOLDER", "/data/Prices"))),
        Accounts("http://127.0.0.1:8090"),
    )
    runner = web.AppRunner(app(assistant), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", int(os.environ.get("ASSISTANT_PORT", "8091"))).start()
    print("Ready", flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
