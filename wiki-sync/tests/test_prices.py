import gzip
import json
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from prices.api import HOUR, HourNotAvailable, PriceApi, PriceError
from prices.log import DAY, RETRY, PriceLog
from prices.store import Store, StoreError, month_hours


def at(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


class FakeServer:
    """Behaves like the price server, with answers in the format that we saw on 2026-12-30."""

    def __init__(self) -> None:
        self.now = at("2026-10-03T12:20:00")
        self.requests: list[str] = []
        self.agents: set[str] = set()
        self.ignore_time = False
        self.absent: set[int] = set()
        self.code = 200
        self.mapping = [{"id": 6, "name": "Cannon base", "limit": 11}, {"id": 2, "name": "Steel cannonball"}]
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                url = urlparse(self.path)
                outer.requests.append(self.path)
                outer.agents.add(self.headers["User-Agent"])
                body = gzip.compress(json.dumps(outer.answer(url.path, parse_qs(url.query))).encode())
                self.send_response(outer.code)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: object) -> None:
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def answer(self, path: str, query: dict) -> object:
        if path == "/mapping":
            return self.mapping
        if path == "/latest":
            return {"data": {"2": {"high": 253, "highTime": 5, "low": 246, "lowTime": 6},
                             "9": {"high": 3_000_000_000, "highTime": 5, "low": None, "lowTime": None}}}
        newest = self.now // HOUR * HOUR - HOUR
        hour = int(query["timestamp"][0])
        if self.ignore_time or hour in self.absent:
            hour = newest if self.ignore_time else newest - HOUR * 5000
        return {"data": {"2": {"avgHighPrice": 245.97, "highPriceVolume": hour // HOUR, "avgLowPrice": 242.09, "lowPriceVolume": 4},
                         "6": {"avgHighPrice": None, "highPriceVolume": 0, "avgLowPrice": 215861.07, "lowPriceVolume": 14}},
                "timestamp": hour}


class PriceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.server = FakeServer()
        self.addCleanup(self.server.http.server_close)
        self.addCleanup(self.server.http.shutdown)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "Prices"
        self.lines: list[str] = []
        self.api = PriceApi("owner@example.org", "test", self.server.url, timeout=5)

    def sleep(self, seconds: float) -> None:
        self.server.now += seconds

    def log(self, first: str = "2026-10-01T00:00:00") -> PriceLog:
        return PriceLog(self.api, Store(self.folder), at(first), lambda: self.server.now, self.sleep, self.lines.append)

    def status(self) -> dict:
        return json.loads((self.folder / "status.json").read_text())

    def test_first_start_gets_all_hours_and_a_second_start_gets_none_again(self) -> None:
        log = self.log()
        wait = log.round()
        self.assertEqual(len(log.saved), 60)  # 2 days and 12 hours
        self.assertEqual(self.status()["missing"], 0)
        self.assertEqual(self.status()["newest_hour"], at("2026-10-03T11:00:00"))
        next_time = datetime.fromtimestamp(self.server.now + wait, timezone.utc)
        self.assertEqual((next_time.hour, next_time.minute), (13, 5))
        self.assertTrue(all("owner@example.org" in agent and "osrs-assistant" in agent for agent in self.server.agents))
        self.server.requests.clear()
        self.log().round()
        self.assertEqual(self.server.requests, ["/mapping"])

    def test_the_status_is_there_before_the_old_hours(self) -> None:
        log = self.log()
        hours: list[int] = []
        log.sleep = lambda seconds: hours.append(self.status()["hours"])
        log.round()
        self.assertEqual(hours[0], 1)

    def test_values_are_exact(self) -> None:
        log = self.log("2026-10-03T11:00:00")
        log.round()
        row = log.store.db.execute("SELECT * FROM read_parquet(?) ORDER BY item", [f"{self.folder}/hour/*/*.parquet"]).fetchall()
        hour = at("2026-10-03T11:00:00")
        self.assertEqual(row, [(hour, 2, 245.97, hour // HOUR, 242.09, 4, "jagex"), (hour, 6, None, 0, 215861.07, 14, "jagex")])
        latest = log.store.db.execute("SELECT high, low FROM read_parquet(?) WHERE item = 9", [f"{self.folder}/latest/*/*.parquet"])
        self.assertEqual(latest.fetchall(), [(3_000_000_000, None)])

    def test_refuses_an_answer_for_a_different_hour(self) -> None:
        self.server.ignore_time = True
        with self.assertRaises(HourNotAvailable):
            self.api.hour(at("2026-10-01T00:00:00"))
        self.server.requests.clear()
        log = self.log()
        log.round()
        self.assertEqual(log.saved, {at("2026-10-03T11:00:00")})
        self.assertEqual(len([r for r in self.server.requests if r.startswith("/1h")]), 4)  # the newest hour and 3 tries
        self.server.requests.clear()
        self.sleep(HOUR)
        log.round()
        self.assertEqual(len([r for r in self.server.requests if r.startswith("/1h")]), 1, "no more old hours today")

    def test_one_absent_hour_does_not_block_the_others(self) -> None:
        gap = at("2026-10-02T05:00:00")
        self.server.absent.add(gap)
        log = self.log()
        log.round()
        self.assertEqual(log.missing(), [gap])
        self.server.absent.clear()
        log.round()
        self.assertEqual(log.missing(), [])

    def test_hours_that_failed_come_last_on_the_next_day(self) -> None:
        self.server.absent.update(at("2026-10-03T10:00:00") - HOUR * n for n in range(3))
        log = self.log()
        log.round()
        self.assertEqual(len(log.saved), 1)
        self.sleep(DAY + 1)
        log.round()
        self.assertEqual(set(log.missing()), self.server.absent)

    def test_fills_the_hours_after_a_stop(self) -> None:
        self.log().round()
        self.sleep(HOUR * 9)
        log = self.log()
        log.round()
        self.assertEqual(log.missing(), [])
        self.assertEqual(len(log.saved), 69)

    def test_tries_again_if_the_newest_hour_is_not_ready(self) -> None:
        self.server.absent.add(at("2026-10-03T11:00:00"))
        log = self.log("2026-10-03T10:00:00")
        self.assertEqual(log.round(), RETRY)
        self.assertIsNone(self.status()["problem"])

    def test_a_server_error_keeps_the_log_and_hides_the_contact(self) -> None:
        self.log("2026-10-03T10:00:00").round()
        self.server.code = 500
        self.sleep(DAY)
        log = self.log("2026-10-03T10:00:00")
        self.assertEqual(log.round(), RETRY)
        self.assertEqual(self.status()["hours"], 2)
        self.assertIn("500", self.status()["problem"])
        self.server.http.shutdown()
        self.server.http.server_close()
        with self.assertRaises(PriceError):
            self.api.latest()
        self.assertNotIn("example.org", " ".join(self.lines) + json.dumps(self.status()))

    def test_a_finished_month_becomes_one_file_with_the_same_data(self) -> None:
        self.server.now = at("2026-10-31T23:30:00")
        log = self.log("2026-10-01T00:00:00")
        log.round()
        query = f"SELECT * FROM read_parquet('{self.folder}/hour/**/*.parquet') WHERE hour < {at('2026-11-01T00:00:00')} ORDER BY ALL"
        before = log.store.db.execute(query).fetchall()
        self.server.now = max(self.server.now, at("2026-11-01T00:30:00"))
        log.round()
        self.assertTrue((self.folder / "hour" / "2026-10.parquet").exists())
        self.assertFalse((self.folder / "hour" / "2026-10").exists())
        after = log.store.db.execute(query).fetchall()
        self.assertEqual(len(after), 744 * 2)
        self.assertLessEqual(set(before), set(after))
        self.server.requests.clear()
        again = self.log("2026-10-01T00:00:00")
        self.assertEqual(again.missing(), log.missing())

    def test_a_month_with_an_absent_hour_stays_open(self) -> None:
        store = Store(self.folder)
        hours = month_hours("2026-10")
        for hour in hours[:-1]:
            store.add("hour", hour, [(2, 1.5, 1, 1.0, 1)])
        self.assertFalse(store.join_month("hour", "2026-10", complete=True))
        store.add("hour", hours[-1], [(2, 1.5, 1, 1.0, 1)])
        # A power failure after the month file was written: the small files are still there.
        month = self.folder / "hour" / "2026-10"
        parts = {p.name: p.read_bytes() for p in month.iterdir()}
        self.assertTrue(store.join_month("hour", "2026-10", complete=True))
        month.mkdir()
        for name in list(parts)[:5]:
            (month / name).write_bytes(parts[name])
        self.assertTrue(store.join_month("hour", "2026-10", complete=True))
        # A month file that does not agree must not remove the small files.
        month.mkdir()
        wrong = Store(self.folder / "other")
        wrong.add("hour", hours[0], [(2, 9.9, 1, 1.0, 1)])
        (month / "01T00.parquet").write_bytes((self.folder / "other/hour/2026-10/01T00.parquet").read_bytes())
        with self.assertRaises(StoreError):
            store.join_month("hour", "2026-10", complete=True)
        self.assertTrue((month / "01T00.parquet").exists())

    def test_never_changes_an_hour_that_is_there(self) -> None:
        store = Store(self.folder)
        hour = at("2026-10-01T00:00:00")
        self.assertTrue(store.add("hour", hour, [(2, 1.5, 1, 1.0, 1)]))
        path = self.folder / "hour/2026-10/01T00.parquet"
        first = path.read_bytes()
        self.assertFalse(store.add("hour", hour, [(2, 7.0, 1, 1.0, 1)]))
        self.assertEqual(path.read_bytes(), first)

    def test_keeps_the_item_list_only_if_it_changed(self) -> None:
        log = self.log("2026-10-03T11:00:00")
        log.round()
        self.sleep(DAY)
        log.round()
        self.server.mapping.append({"id": 99, "name": "New sword"})
        self.sleep(DAY)
        log.round()
        self.assertEqual([p.name for p in sorted((self.folder / "items").iterdir())], ["2026-10-03.json", "2026-10-05.json"])


if __name__ == "__main__":
    unittest.main()
