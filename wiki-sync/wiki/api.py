"""Requests to the OSRS Wiki: one at a time, with a pause, and it waits if the wiki is busy."""

from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Iterator

API_URL = "https://oldschool.runescape.wiki/api.php"
PAUSE = 1.0
TRIES = 6
GROUP = 50  # The most pages that the wiki gives with their text in one answer.


class WikiProblem(Exception):
    """The check cannot continue now. What is saved stays, and a later check continues there."""


class WikiApi:
    def __init__(self, user_agent: str, url: str = API_URL, sleep: Callable[[float], None] = time.sleep) -> None:
        self.user_agent, self.url, self.sleep = user_agent, url, sleep
        self.requests = 0

    def _get(self, params: dict[str, str]) -> dict[str, Any]:
        # maxlag: the wiki refuses the request if its servers are busy. This is the polite way for programs.
        query = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": "2", "maxlag": "5", **params})
        # POST, because a list of page IDs or a "continue" text can be long.
        request = urllib.request.Request(
            self.url, data=query.encode(), headers={"User-Agent": self.user_agent, "Accept-Encoding": "gzip"}
        )
        problem = ""
        for attempt in range(TRIES):
            self.sleep(PAUSE if attempt == 0 else min(300, 10 * 3 ** (attempt - 1)))
            self.requests += 1
            try:
                with urllib.request.urlopen(request, timeout=120) as response:
                    body = response.read()
                    if response.headers.get("Content-Encoding") == "gzip":
                        body = gzip.decompress(body)
                answer = json.loads(body)
            except urllib.error.HTTPError as error:
                problem = f"the wiki answered with code {error.code}"
                if error.code in (401, 403, 404):
                    break  # More tries do not help, and can make a block longer.
                continue
            except (OSError, EOFError, ValueError) as error:
                # Never the request itself: it contains the contact of the owner.
                problem = f"no usable answer from the wiki ({type(error).__name__})"
                continue
            if not isinstance(answer, dict):
                raise WikiProblem("the answer of the wiki has an unknown format")
            refusal = answer.get("error") or {}
            code = refusal.get("code")
            if code in ("maxlag", "ratelimited", "readonly"):
                problem = "the wiki is busy"
                continue
            if code:
                raise WikiProblem(f"the wiki refused the question ({code}: {str(refusal.get('info'))[:200]})")
            return answer
        raise WikiProblem(problem)

    def _all(self, params: dict[str, str]) -> Iterator[dict[str, Any]]:
        """All parts of an answer that does not fit in one."""
        more: dict[str, str] = {}
        while True:
            answer = self._get({**params, **more})
            yield answer.get("query") or {}
            following = answer.get("continue")
            if not following:
                return
            following = {name: str(value) for name, value in following.items()}
            if following == more:
                raise WikiProblem("the wiki gives the same part again")
            more = following

    def pages(self) -> Iterator[list[tuple[int, str, int]]]:
        """ID, title and newest revision of each article."""
        for query in self._all({"generator": "allpages", "gapnamespace": "0", "gapfilterredir": "nonredirects",
                                "gaplimit": "500", "prop": "info"}):
            try:
                yield [(int(p["pageid"]), str(p["title"]), int(p["lastrevid"])) for p in query.get("pages", [])]
            except (KeyError, TypeError, ValueError):
                raise WikiProblem("the page list has an unknown format") from None

    def redirects(self) -> list[tuple[str, str, str | None]]:
        """Other names of articles: name, title of the article, heading in the article.

        The wiki has no single list with both sides. One list has the ID and the name of each redirect,
        the other has the ID and the article that it goes to.
        """
        names: dict[int, str] = {}
        found: list[tuple[str, str, str | None]] = []
        try:
            for query in self._all({"list": "allpages", "apnamespace": "0", "apfilterredir": "redirects", "aplimit": "500"}):
                names.update({int(p["pageid"]): str(p["title"]) for p in query.get("allpages", [])})
            for query in self._all({"list": "allredirects", "arnamespace": "0", "arlimit": "500",
                                    "arprop": "ids|title|fragment|interwiki"}):
                for r in query.get("allredirects", []):
                    # A redirect to a different wiki, or from a page that is not an article, is not a name.
                    if int(r["fromid"]) in names and not r.get("interwiki"):
                        found.append((names[int(r["fromid"])], str(r["title"]), r.get("fragment")))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise WikiProblem("the list of other names has an unknown format") from None
        return found

    def texts(self, ids: list[int]) -> list[tuple[int, str, int, str, str]]:
        """ID, title, revision, time and text. A page that somebody deleted a moment ago is absent."""
        if len(ids) > GROUP:
            raise ValueError("too many pages for one request")
        found = {}
        for query in self._all({"prop": "revisions", "rvprop": "ids|timestamp|content", "rvslots": "main",
                                "pageids": "|".join(map(str, ids))}):
            for page in query.get("pages", []):
                for revision in page.get("revisions") or []:
                    try:
                        text = revision["slots"]["main"]["content"]
                        found[int(page["pageid"])] = (int(page["pageid"]), str(page["title"]), int(revision["revid"]),
                                                      str(revision["timestamp"]), str(text))
                    except (KeyError, TypeError, ValueError):
                        raise WikiProblem("a page has an unknown format") from None
        return list(found.values())
