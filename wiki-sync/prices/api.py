"""Requests to the OSRS Wiki price API. One bulk request for all items, never one for each item."""

from __future__ import annotations

import gzip
import json
import urllib.error
import urllib.request
from typing import Any

BASE_URL = "https://prices.runescape.wiki/api/v2/osrs"
HOUR = 3600


class PriceError(Exception):
    """The request failed. A later try can work."""


class HourNotAvailable(PriceError):
    """The server answered, but not with the hour that we asked for."""


class PriceApi:
    def __init__(self, contact: str, version: str, base_url: str = BASE_URL, timeout: float = 60) -> None:
        self.base_url = base_url
        self.timeout = timeout
        self.user_agent = (
            f"osrs-assistant/{version} (hourly price log for a private Discord bot; "
            f"github.com/SilentChissi725/osrs-assistant; contact: {contact})"
        )

    def _get(self, path: str) -> Any:
        request = urllib.request.Request(
            self.base_url + path, headers={"User-Agent": self.user_agent, "Accept-Encoding": "gzip"}
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            return json.loads(body)
        except urllib.error.HTTPError as error:
            raise PriceError(f"the price server answered with code {error.code}") from None
        except (OSError, EOFError, ValueError) as error:
            # Never put the request in the message: it contains the contact of the owner.
            raise PriceError(f"no usable answer from the price server ({type(error).__name__})") from None

    def hour(self, start: int) -> list[tuple]:
        """Average prices and volumes of the hour that begins at `start`: (item, high, high volume, low, low volume)."""
        answer = self._get(f"/1h?timestamp={start}")
        # Without this check, a server that ignores the time would fill old hours with new prices.
        if not isinstance(answer, dict) or answer.get("timestamp") != start:
            raise HourNotAvailable("the price server did not give the hour that we asked for")
        return [
            (int(item), row.get("avgHighPrice"), row.get("highPriceVolume") or 0,
             row.get("avgLowPrice"), row.get("lowPriceVolume") or 0)
            for item, row in self._items(answer)
        ]

    def latest(self) -> list[tuple]:
        """Newest single trades: (item, high, high time, low, low time)."""
        return [
            (int(item), row.get("high"), row.get("highTime"), row.get("low"), row.get("lowTime"))
            for item, row in self._items(self._get("/latest"))
        ]

    def items(self) -> list[dict[str, Any]]:
        answer = self._get("/mapping")
        if not isinstance(answer, list) or not answer or not all(isinstance(i, dict) and "id" in i for i in answer):
            raise PriceError("the item list has an unknown format")
        return sorted(answer, key=lambda item: item["id"])

    @staticmethod
    def _items(answer: Any) -> Any:
        if not isinstance(answer, dict) or not isinstance(answer.get("data"), dict):
            raise PriceError("the prices have an unknown format")
        return answer["data"].items()
