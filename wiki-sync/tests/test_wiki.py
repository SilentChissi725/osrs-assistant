import gzip
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from search.query import Search
from wiki.api import WikiApi, WikiProblem
from wiki.store import Store
from wiki.sync import WikiSync, next_check


def at(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


class FakeWiki:
    """The part of MediaWiki that we use. Small groups, so that each answer has more than one part."""

    def __init__(self) -> None:
        self.pages = {i: [f"Page {i:04}", 1000 + i, f"Text of page {i} é"] for i in range(1, 131)}
        self.names = {f"Name {i:03}": f"Page {i:04}" for i in range(1, 40)}
        self.requests: list[dict[str, str]] = []
        self.busy = 0
        self.code = 200
        self.split = 7  # texts in one answer
        self.agents: set[str] = set()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                query = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode(), keep_blank_values=True)
                params = {name: values[0] for name, values in query.items()}
                outer.requests.append(params)
                outer.agents.add(self.headers["User-Agent"])
                body = gzip.compress(json.dumps(outer.answer(params)).encode())
                self.send_response(outer.code)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: object) -> None:
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}/api.php"

    def edit(self, id: int, text: str, title: str | None = None) -> None:
        self.pages[id] = [title or self.pages.get(id, [f"Page {id:04}"])[0], 50_000 + len(self.requests) + id, text]

    def answer(self, p: dict[str, str]) -> dict:
        assert p["maxlag"] == "5" and p["formatversion"] == "2"
        if self.busy:
            self.busy -= 1
            return {"error": {"code": "maxlag", "info": "Waiting"}}
        if "pageids" in p:
            ids = [int(i) for i in p["pageids"].split("|")]
            assert len(ids) <= 50
            start = int(p.get("rvcontinue", 0))
            result = []
            for number, id in enumerate(ids):
                if id not in self.pages:
                    result.append({"pageid": id, "missing": True})
                    continue
                title, revision, text = self.pages[id]
                page = {"pageid": id, "ns": 0, "title": title}
                if start <= number < start + self.split:
                    page["revisions"] = [{"revid": revision, "parentid": 1, "timestamp": "2026-12-30T10:00:00Z",
                                          "slots": {"main": {"contentmodel": "wikitext", "contentformat": "text/x-wiki", "content": text}}}]
                result.append(page)
            more = start + self.split < len(ids)
            return {"query": {"pages": result}, **({"continue": {"rvcontinue": start + self.split, "continue": "||"}} if more else {"batchcomplete": True})}
        if p.get("generator") == "allpages" and "redirects" in p:
            # The real wiki refuses this: executeGenerator() in ApiQueryAllPages.php of MediaWiki.
            return {"error": {"code": "params", "info": "Use gapfilterredir=nonredirects instead of redirects when using allpages as a generator."}}
        ids = {name: 9000 + number for number, name in enumerate(sorted(self.names))}
        if p.get("list") == "allredirects":
            assert p["arprop"] == "ids|title|fragment|interwiki"
            key, name = "arcontinue", "allredirects"
            items = [(f"{to}|{ids[a]}", {"fromid": ids[a], "ns": 0, "title": to, **({"fragment": "Uses"} if a.endswith("1") else {})})
                     for a, to in self.names.items()]
            items += [("Page 0002|7", {"fromid": 7, "ns": 0, "title": "Page 0002"}),
                      (f"Other|{ids.get('Name 005')}", {"fromid": ids.get("Name 005"), "ns": 0, "title": "Other", "interwiki": "rsw"})]
        elif p.get("list") == "allpages":
            assert p["apfilterredir"] == "redirects"
            key, name = "apcontinue", "allpages"
            items = [(a, {"pageid": id, "ns": 0, "title": a}) for a, id in ids.items()]
        else:
            assert p["gapfilterredir"] == "nonredirects" and p["prop"] == "info"
            key, name = "gapcontinue", "pages"
            items = [(v[0], {"pageid": id, "ns": 0, "title": v[0], "lastrevid": v[1], "length": 5}) for id, v in self.pages.items()]
        items = [i for i in sorted(items, key=lambda i: i[0]) if i[0] >= p.get(key, "")]
        part, rest = items[:25], items[25:]
        return {"query": {name: [i[1] for i in part]},
                **({"continue": {key: rest[0][0], "continue": f"{key}||"}} if rest else {"batchcomplete": True})}


class WikiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.wiki = FakeWiki()
        self.addCleanup(self.wiki.http.server_close)
        self.addCleanup(self.wiki.http.shutdown)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "Wiki"
        self.now = at("2026-12-31T18:00:00")
        self.waits: list[float] = []
        self.lines: list[str] = []

    def sync(self) -> WikiSync:
        store = Store(self.folder)
        self.addCleanup(store.db.close)
        api = WikiApi("test-agent", self.wiki.url, self.waits.append)
        return WikiSync(api, store, lambda: self.now, self.waits.append, self.lines.append)

    def same_as_wiki(self, sync: WikiSync) -> None:
        ours = {id: [title, revision, sync.store.text(id)] for id, (revision, title) in sync.store.revisions().items()}
        self.assertEqual(ours, self.wiki.pages)

    def downloads(self) -> int:
        return sum("pageids" in request for request in self.wiki.requests)

    def start_copy(self, change=lambda id, page: page) -> None:
        raw = self.folder / "start-copy" / "raw"
        raw.mkdir(parents=True)
        for id, (title, revision, text) in self.wiki.pages.items():
            page = change(id, {"page_id": id, "title": title, "revid": revision, "touched": "x", "wikitext": text, "html": ""})
            (raw / f"{id}.json.gz").write_bytes(gzip.compress(json.dumps(page).encode()))

    def test_first_download_and_a_second_check_that_downloads_nothing(self) -> None:
        sync = self.sync()
        sync.check()
        self.same_as_wiki(sync)
        names = {name: title for name, title in sync.store.db.execute("SELECT name, title FROM redirects")}
        self.assertEqual(names, self.wiki.names)
        self.assertEqual(sync.store.db.execute("SELECT title, heading FROM redirects WHERE name = 'Name 011'").fetchone(), ("Page 0011", "Uses"))
        self.assertTrue(all(wait >= 1 for wait in self.waits), "a pause before each request")
        self.assertEqual(len(self.waits), len(self.wiki.requests))
        self.wiki.requests.clear()
        sync.check()
        self.assertEqual(self.downloads(), 0)

    def test_builds_the_search_only_after_a_change(self) -> None:
        sync = self.sync()
        sync.build_search()
        target = self.folder / "search.db"
        self.assertFalse(target.exists(), "no search before the first complete check")
        sync.check()
        sync.build_search()
        first = target.stat().st_mtime_ns
        self.sync().build_search()
        self.assertEqual(target.stat().st_mtime_ns, first, "a new start does not build it again")
        self.wiki.edit(5, "Now with a [[dragon]]")
        self.now += 60
        sync.check()
        sync.build_search()
        self.assertNotEqual(target.stat().st_mtime_ns, first)
        search = Search(target)
        self.addCleanup(search.close)
        self.assertEqual(search.find("dragon")[0].title, "Page 0005")

    def test_downloads_only_what_changed(self) -> None:
        sync = self.sync()
        sync.check()
        self.wiki.edit(5, "new text")
        self.wiki.edit(900, "new page")
        self.wiki.edit(6, "moved", title="A new name")
        self.wiki.pages[7][0] = "Only the name"
        del self.wiki.pages[8]
        self.wiki.names["Page 0008"] = "Page 0005"
        self.wiki.requests.clear()
        sync.check()
        self.same_as_wiki(sync)
        asked = [r["pageids"] for r in self.wiki.requests if "pageids" in r]
        self.assertEqual(set(asked[0].split("|")), {"5", "6", "900"})
        self.assertEqual(sync.store.fact("checked"), {"time": int(self.now), "changed": 3, "deleted": 1})

    def test_uses_the_start_copy(self) -> None:
        self.start_copy(lambda id, page: {**page, "revid": 1, "wikitext": "old"} if id == 3 else {**page, "wikitext": ""} if id == 4 else page)
        (self.folder / "start-copy" / "raw" / "9.json.gz").write_bytes(b"damaged")
        sync = self.sync()
        sync.use_start_copy()
        self.assertEqual(sync.store.count(), 128)
        sync.check()
        self.same_as_wiki(sync)
        self.assertEqual(sync.store.fact("start_copy"), "good")
        self.assertEqual(sync.store.fact("checked")["changed"], 3)

    def test_refuses_a_start_copy_that_is_not_exact(self) -> None:
        self.start_copy(lambda id, page: {**page, "wikitext": page["wikitext"][:-3]})
        sync = self.sync()
        sync.use_start_copy()
        with self.assertRaises(WikiProblem):
            sync.check()
        sync.use_start_copy()
        self.assertEqual(sync.store.count(), 0)
        sync.check()
        self.same_as_wiki(sync)

    def test_continues_after_a_stop(self) -> None:
        sync = self.sync()
        texts, calls = sync.api.texts, []

        def stops(ids):
            calls.append(ids)
            if len(calls) == 2:
                raise WikiProblem("stop")
            return texts(ids)

        sync.api.texts = stops
        with self.assertRaises(WikiProblem):
            sync.check()
        self.assertEqual(sync.store.count(), 50)
        self.assertIsNone(sync.store.fact("checked"))
        again = self.sync()
        self.wiki.requests.clear()
        again.check()
        self.same_as_wiki(again)
        self.assertNotIn("1", {id for r in self.wiki.requests if "pageids" in r for id in r["pageids"].split("|")})

    def test_a_strange_answer_does_not_delete_the_copy(self) -> None:
        sync = self.sync()
        sync.check()
        pages, self.wiki.pages = self.wiki.pages, {1: self.wiki.pages[1]}
        with self.assertRaises(WikiProblem):
            sync.check()
        self.assertEqual(sync.store.count(), 130)
        self.wiki.pages, names = pages, self.wiki.names
        self.wiki.names = {}
        with self.assertRaises(WikiProblem):
            sync.check()
        self.assertEqual(sync.store.count("redirects"), len(names))

    def test_waits_longer_if_the_wiki_is_busy_and_stops_if_it_refuses(self) -> None:
        sync = self.sync()
        self.wiki.busy = 3
        sync.check()
        self.same_as_wiki(sync)
        self.assertEqual(self.waits[:4], [1.0, 10, 30, 90])
        self.wiki.requests.clear()
        self.wiki.code = 403
        with self.assertRaisesRegex(WikiProblem, "403"):
            sync.check()
        self.assertEqual(len(self.wiki.requests), 1)

    def test_a_different_format_stops_with_a_reason(self) -> None:
        for answer in ({"query": {"pages": [{"pageid": 1, "title": "x"}]}}, {"query": {"pages": {"1": {}}}}, [], {"error": {"code": "badvalue"}}):
            self.wiki.answer = lambda _p, answer=answer: answer
            with self.assertRaises(WikiProblem):
                self.sync().check()

    def test_the_log_says_why_the_wiki_refused(self) -> None:
        self.wiki.answer = lambda _p: {"error": {"code": "params", "info": "Use something else"}}
        with self.assertRaisesRegex(WikiProblem, "params: Use something else"):
            self.sync().check()

    def test_the_time_of_the_next_check(self) -> None:
        self.assertEqual(next_check(at("2026-12-31T04:59:00")), at("2026-12-31T05:00:00"))  # a Thursday
        self.assertEqual(next_check(at("2026-12-31T05:00:00")), at("2027-01-07T05:00:00"))
        self.assertEqual(next_check(at("2027-01-01T12:00:00")), at("2027-01-07T05:00:00"))

    def test_runs_when_due_and_when_the_owner_asks(self) -> None:
        sync = self.sync()
        checks: list[float] = []

        class Stop(Exception):
            pass

        def check() -> None:
            checks.append(self.now)
            if len(checks) == 2:
                raise WikiProblem("no internet")
            sync.store.set_fact("checked", {"time": int(self.now), "changed": 0, "deleted": 0})

        def sleep(seconds: float) -> None:
            self.now += seconds
            if self.now > at("2027-01-08T00:00:00"):
                raise Stop
            if len(checks) == 1 and self.now >= at("2027-01-02T00:00:00"):
                (self.folder / "update-now").touch()

        sync.check, sync.sleep = check, sleep
        with self.assertRaises(Stop):
            sync.run()
        times = [datetime.fromtimestamp(t, timezone.utc).strftime("%d %H:%M") for t in checks]
        # At the start, when the owner asks (it fails), one hour later, and on Thursday.
        self.assertEqual(times, ["31 18:00", "02 00:00", "02 01:00", "07 05:00"])

    def test_the_status(self) -> None:
        sync = self.sync()
        seen = []
        report = sync.report
        sync.report = lambda: (report(), seen.append(json.loads((self.folder / "status.json").read_text())))
        sync.check()
        self.assertEqual([s["work"] for s in seen[:2]], [{"step": "list", "done": 0, "all": None}, {"step": "pages", "done": 50, "all": 130}])
        self.assertEqual(seen[2]["pages"], 100)

    def test_without_a_contact_it_does_not_start(self) -> None:
        for program in ("wiki", "prices"):
            environment = {**os.environ, "WIKI_CONTACT": " \n", "WIKI_FOLDER": str(self.folder), "PRICES_FOLDER": str(self.folder / "p")}
            result = subprocess.run([sys.executable, "-m", program], env=environment, capture_output=True, text=True, timeout=30,
                                    cwd=Path(__file__).parents[1])
            self.assertEqual(result.returncode, 78, result.stderr)
            self.assertIn("Contact for the OSRS Wiki", result.stdout)


if __name__ == "__main__":
    unittest.main()
