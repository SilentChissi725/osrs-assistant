"""Start with: python3 -m accounts"""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

from aiohttp import web

from .store import Accounts
from .web import certificate, private_app, public_app

PUBLIC_PORT = int(os.environ.get("PUBLIC_PORT", "8443"))
PRIVATE_PORT = int(os.environ.get("PRIVATE_PORT", "8090"))


async def main() -> None:
    folder = Path(os.environ.get("ACCOUNTS_FOLDER", "/data/Accounts"))
    folder.mkdir(parents=True, exist_ok=True)
    address = os.environ.get("PUBLIC_ADDRESS", "").strip()
    if address and not re.fullmatch(r"[A-Za-z0-9.-]+:\d{1,5}", address):
        print("PUBLIC_ADDRESS must look like name.example.com:12345, without https://. Linking is off.", flush=True)
        address = ""
    accounts = Accounts(folder / "accounts.db")
    context, fingerprint = certificate(folder / "tls")
    apps = [(public_app(accounts), "0.0.0.0", PUBLIC_PORT, context), (private_app(accounts, address, fingerprint), "127.0.0.1", PRIVATE_PORT, None)]
    for app, host, port, tls in apps:
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, host, port, ssl_context=tls).start()
    print("Ready. " + ("Players can link accounts" if address else "PUBLIC_ADDRESS is empty, so nobody can link an account yet"), flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
