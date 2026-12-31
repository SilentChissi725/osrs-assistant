"""Two web servers in one program.

Public: only the routes for the uploader, with TLS. Other computers reach it through the tunnel.
Private: for the Discord bot, on 127.0.0.1 in the container only.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import ssl
import subprocess
import time
import zlib
from collections import deque
from pathlib import Path
from typing import Any, Awaitable, Callable

from aiohttp import web
from search.query import Box

from . import hiscores
from .store import CODE_SECONDS, Accounts, Refused

MAX_PACKED = 1_000_000
MAX_DATA = 2_000_000
MIN_SECONDS = 10  # between two uploads of one PC
HISCORES_SECONDS = 24 * 3600
PAIR_TRIES = 30  # for all players together, in 10 minutes

AskHiscores = Callable[[str], Awaitable[dict[str, Any] | None]]
Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


@web.middleware
async def errors(request: web.Request, handler: Handler) -> web.StreamResponse:
    try:
        return await handler(request)
    except Refused as error:
        return web.json_response({"error": str(error)}, status=error.status)
    except web.HTTPException as error:
        return web.json_response({"error": error.reason}, status=error.status)
    except Exception as error:  # noqa: BLE001
        # No details: the data of a player can be in the message.
        print(f"Error in {request.method} {request.path}: {type(error).__name__}", flush=True)
        return web.json_response({"error": "The server has a problem. The uploader tries again."}, status=500)


def unpack(body: bytes) -> Any:
    try:
        unpacker = zlib.decompressobj(wbits=31)
        text = unpacker.decompress(body, MAX_DATA + 1)
        if len(text) > MAX_DATA:
            raise Refused(413, "The data is too large.")
        if not unpacker.eof:
            raise ValueError
        return json.loads(text)
    except (zlib.error, ValueError, RecursionError):
        raise Refused(400, "The data is not complete.") from None


def public_app(accounts: Accounts, clock: Callable[[], float] = time.monotonic) -> web.Application:
    pairs: deque[float] = deque(maxlen=PAIR_TRIES)
    uploads: dict[str, float] = {}

    def token(request: web.Request) -> str:
        kind, _, value = request.headers.get("Authorization", "").partition(" ")
        if kind != "Bearer" or not value:
            raise Refused(401, "This PC is not linked.")
        return value

    async def pair(request: web.Request) -> web.Response:
        now = clock()
        if len(pairs) == PAIR_TRIES and now - pairs[0] < 600:
            raise Refused(429, "Too many tries. Wait 10 minutes.")
        pairs.append(now)
        try:
            code = (await request.json())["code"]
        except (ValueError, KeyError, TypeError):
            code = None
        if not isinstance(code, str):
            raise Refused(400, "The link text is not complete. Copy all of it.")
        return web.json_response({"token": accounts.pair(code)})

    async def snapshot(request: web.Request) -> web.Response:
        secret = token(request)
        # First the token, then the data: an unknown PC cannot make the server read much.
        discord = accounts.device(secret)
        name = hashlib.sha256(secret.encode()).hexdigest()
        now = clock()
        if now - uploads.get(name, -MIN_SECONDS) < MIN_SECONDS:
            raise Refused(429, "Too many uploads. The uploader waits.")
        uploads[name] = now
        result = accounts.save(discord, unpack(await request.read()))
        if result["new"]:
            print("A new account is linked", flush=True)
        return web.json_response(result)

    async def health(_: web.Request) -> web.Response:
        return web.json_response({"ok": True})

    app = web.Application(middlewares=[errors], client_max_size=MAX_PACKED)
    app.add_routes([web.post("/v1/pair", pair), web.post("/v1/snapshot", snapshot), web.get("/v1/health", health)])
    return app


def link_text(address: str, fingerprint: str, code: str) -> str:
    """The text that the player copies from Discord. The uploader accepts only the server with this fingerprint."""
    data = json.dumps({"a": address, "f": fingerprint, "c": code}, separators=(",", ":")).encode()
    return "OSRS1-" + base64.urlsafe_b64encode(data).decode().rstrip("=")


def address_problem(address: str) -> str | None:
    """Text for the owner if players cannot link with this address."""
    if not address:
        return "the field Upload address (PUBLIC_ADDRESS) of the container is empty"
    name, colon, port = address.partition(":")
    if "/" in address or not re.fullmatch(r"[A-Za-z0-9.-]+", name):
        return "the field Upload address (PUBLIC_ADDRESS) must look like name.example.com, without https://"
    if colon and not (port.isascii() and port.isdigit() and 0 < int(port) < 65536):
        return "the port in the field Upload address (PUBLIC_ADDRESS) must be a number from 1 to 65535"
    if not colon and not re.search(r"[A-Za-z]", name):
        return "an IP address in the field Upload address (PUBLIC_ADDRESS) needs a port, for example 10.0.0.2:28443"
    # A name without a port: the uploader finds the port in DNS.
    return None


def private_app(
    accounts: Accounts, address: str, fingerprint: str, ask_hiscores: AskHiscores = hiscores.fetch, wiki: Box | None = None
) -> web.Application:
    waiting: dict[str, asyncio.Lock] = {}

    async def body(request: web.Request) -> tuple[str, str | None]:
        data = await request.json()
        return str(data["discord"]), data.get("rsn")

    async def register(request: web.Request) -> web.Response:
        discord, _ = await body(request)
        if problem := address_problem(address):
            raise Refused(503, f"Linking is not set up yet: {problem}.")
        text = link_text(address, fingerprint, accounts.new_code(discord))
        return web.json_response({"text": text, "seconds": CODE_SECONDS})

    async def list_accounts(request: web.Request) -> web.Response:
        return web.json_response(accounts.list(request.query["discord"]))

    async def player(request: web.Request) -> web.Response:
        """All data of the active account, for the assistant."""
        key, rsn = accounts.account(request.query["discord"], None)
        taken, data = accounts.data(key)
        return web.json_response({"rsn": rsn, "taken": taken, "data": data})

    async def kills(request: web.Request) -> web.Response:
        key, rsn = accounts.account(request.query["discord"], request.query.get("rsn") or None)
        problem = None
        # Two questions at the same time must cause only one request.
        async with waiting.setdefault(key, asyncio.Lock()):
            known = accounts.hiscores(key)
            if not known or accounts.now() - known[0] >= HISCORES_SECONDS:
                try:
                    accounts.save_hiscores(key, await ask_hiscores(rsn))
                    known = accounts.hiscores(key)
                except hiscores.NoAnswer as error:
                    problem = str(error)
        asked, data = known or (None, None)
        return web.json_response({"rsn": rsn, "asked": asked, "data": data, "problem": problem})

    async def search(request: web.Request) -> web.Response:
        found = wiki.fresh() if wiki else None
        if not found:
            raise Refused(503, "The wiki copy is not ready yet. `/wiki status` shows the progress.")
        hits = found.find(request.query["question"][:300])
        return web.json_response([{"title": h.title, "heading": h.heading, "text": h.text, "link": h.link} for h in hits])

    async def use(request: web.Request) -> web.Response:
        accounts.use(*await body(request))
        return web.json_response({"ok": True})

    async def unlink(request: web.Request) -> web.Response:
        discord, rsn = await body(request)
        accounts.unlink(discord, rsn or "")
        return web.json_response({"ok": True})

    app = web.Application(middlewares=[errors])
    app.add_routes([web.post("/register", register), web.get("/accounts", list_accounts), web.get("/kills", kills), web.get("/player", player), web.get("/search", search),
                    web.post("/use", use), web.post("/unlink", unlink)])
    return app


def certificate(folder: Path) -> tuple[ssl.SSLContext, str]:
    """Our own certificate, made one time. The link text contains its fingerprint, so no other server can take its place."""
    folder.mkdir(mode=0o700, exist_ok=True)
    key, cert = folder / "key.pem", folder / "cert.pem"
    if not cert.exists():
        new = [folder / "key.new", folder / "cert.new"]
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
             "-days", "36500", "-subj", "/CN=osrs-assistant", "-keyout", str(new[0]), "-out", str(new[1])],
            check=True, capture_output=True,
        )
        new[0].chmod(0o600)
        new[0].replace(key)
        new[1].replace(cert)
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(cert, key)
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
    return context, fingerprint
