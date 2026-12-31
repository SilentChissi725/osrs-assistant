"""The contact that the OSRS Wiki asks for. The owner types it in the settings of the container."""

import os

FATAL_EXIT = 78  # The same number as in bot/src/supervisor.ts: do not start this program again.
PROBLEM = "the field 'Contact for the OSRS Wiki' is empty"


def contact() -> str:
    # It goes in a request header. Only plain text on one line is possible there.
    return " ".join(os.environ.get("WIKI_CONTACT", "").encode("ascii", "ignore").decode().split())


def user_agent(job: str, who: str) -> str:
    version = os.environ.get("APP_VERSION") or "dev"
    return f"osrs-assistant/{version} ({job} for a private Discord bot; github.com/SilentChissi725/osrs-assistant; contact: {who})"
