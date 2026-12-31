"""Start with: python3 -m accounts"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from aiohttp import web
from search.query import Box

from .store import Accounts
from .web import address_problem, certificate, private_app, public_app

PUBLIC_PORT = int(os.environ.get("PUBLIC_PORT", "8443"))
PRIVATE_PORT = int(os.environ.get("PRIVATE_PORT", "8090"))


async def main() -> None:
    folder = Path(os.environ.get("ACCOUNTS_FOLDER", "/data/Accounts"))
    folder.mkdir(parents=True, exist_ok=True)
    address = os.environ.get("PUBLIC_ADDRESS", "").strip()
    problem = address_problem(address)
    accounts = Accounts(folder / "accounts.db")
    context, fingerprint = certificate(folder / "tls")
    apps = [(public_app(accounts), "0.0.0.0", PUBLIC_PORT, context), (private_app(accounts, address, fingerprint, wiki=Box(Path(os.environ.get("WIKI_FOLDER", "/data/Wiki")) / "search.db")), "127.0.0.1", PRIVATE_PORT, None)]
    for app, host, port, tls in apps:
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, host, port, ssl_context=tls).start()
    print("Ready. " + (f"Nobody can link an account yet: {problem}" if problem else "Players can link accounts"), flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
