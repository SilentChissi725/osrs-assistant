import asyncio
import base64
import gzip
import io
import json
import ssl
import tempfile
import unittest
from pathlib import Path

from aiohttp import ClientSession, TCPConnector, web
from aiohttp.test_utils import TestClient, TestServer

from accounts import hiscores
from accounts.store import Accounts, Refused
from search.query import Hit

from accounts.web import MAX_DATA, address_problem, certificate, private_app, public_app

HISCORES = (Path(__file__).parents[2] / "tests/samples/hiscores-example.json").read_text("utf-8")
SAMPLE = json.loads((Path(__file__).parents[2] / "tests/samples/account-example.json").read_text("utf-8"))
NOW = 1_798_700_000


def data(rsn="Tester One", taken=NOW, **more):
    return {**SAMPLE, "rsn": rsn, "timestamp": taken * 1000, **more}


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.store = Accounts(":memory:", lambda: self.now)

    def test_a_code_works_one_time_and_for_10_minutes(self):
        code = self.store.new_code("1")
        token = self.store.pair(code)
        self.assertEqual(self.store.device(token), "1")
        with self.assertRaises(Refused):
            self.store.pair(code)
        late = self.store.new_code("1")
        self.now += 601
        with self.assertRaises(Refused):
            self.store.pair(late)
        first, _second = self.store.new_code("1"), self.store.new_code("1")
        with self.assertRaises(Refused):
            self.store.pair(first)

    def test_no_secret_is_readable_in_the_database(self):
        code = self.store.new_code("1")
        token = self.store.pair(code)
        self.store.new_code("1")
        dump = "\n".join(self.store.db.iterdump())
        self.assertNotIn(token, dump)
        self.assertNotIn(code, dump)

    def test_a_second_player_cannot_take_an_account(self):
        self.store.save("1", data("Tester One"))
        with self.assertRaises(Refused) as caught:
            self.store.save("2", data("tester_one", NOW + 5, totalLevel=1))
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(self.store.list("2"), [])
        self.assertEqual(self.store.list("1")[0]["total_level"], 1827)

    def test_removes_the_windows_user_name(self):
        self.store.save("1", data())
        stored = gzip.decompress(self.store.db.execute("SELECT data FROM accounts").fetchone()[0])
        self.assertNotIn(b"Users", stored)
        self.assertNotIn(b"exportDirectory", stored)
        # What the player does at this moment is private.
        for name in ("location", "combat", "world", "gameState", "status"):
            self.assertNotIn(name, json.loads(stored))
        self.assertIn(b"Slayer helmet (i)", stored)

    def test_removes_the_online_times_of_the_first_version(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "accounts.db"
            old = Accounts(path, lambda: self.now)
            token = old.pair(old.new_code("1"))
            old.db.execute("ALTER TABLE devices ADD COLUMN seen INTEGER NOT NULL DEFAULT 5")
            old.db.close()
            new = Accounts(path, lambda: self.now)
            self.addCleanup(new.db.close)
            self.assertEqual(new.device(token), "1")
            self.assertNotIn("seen", [row["name"] for row in new.db.execute("PRAGMA table_info(devices)")])
            self.assertTrue(new.pair(new.new_code("1")))

    def test_old_data_does_not_replace_new_data(self):
        self.now += 100
        self.store.save("1", data(taken=NOW + 50, totalLevel=1900))
        self.assertFalse(self.store.save("1", data(taken=NOW, totalLevel=1))["stored"])
        self.assertEqual(self.store.list("1")[0]["total_level"], 1900)

    def test_a_wrong_clock_does_not_block_later_data(self):
        self.store.save("1", data(taken=NOW + 10**8))
        self.now += 60
        self.assertTrue(self.store.save("1", data(taken=NOW + 60))["stored"])

    def test_refuses_wrong_data(self):
        for wrong in ([], {}, data(schemaVersion="2.0.0"), data(rsn="<script>"), data(rsn=None), data(taken=0), {**data(), "timestamp": "x"}):
            with self.assertRaises(Refused):
                self.store.save("1", wrong)
        # Sections that are off in the plugin are absent. That is normal.
        self.store.save("1", {"schemaVersion": "1.6.0", "rsn": "A", "timestamp": NOW * 1000})
        self.assertIsNone(self.store.list("1")[0]["bank_seen"])

    def test_the_active_account(self):
        self.store.save("1", data("First", NOW - 10))
        self.store.save("1", data("Second", NOW))
        self.assertEqual(self.store.active("1"), "second")
        self.store.use("1", "FIRST")
        self.assertEqual(self.store.active("1"), "first")
        self.store.use("1", None)
        self.assertEqual(self.store.active("1"), "second")
        self.store.save("2", data("Other"))
        with self.assertRaises(Refused):
            self.store.use("1", "Other")

    def test_unlink_deletes_all_data_and_it_does_not_come_back(self):
        token = self.store.pair(self.store.new_code("1"))
        self.store.save("1", data("First"))
        self.store.save("1", data("Second"))
        self.store.save_hiscores("first", {"kills": {}})
        self.store.unlink("1", "First")
        self.store.save_hiscores("first", {"kills": {}})  # an answer that came too late
        with self.assertRaises(Refused):
            self.store.save("1", data("First", NOW + 60))
        self.store.pair(self.store.new_code("1"))
        self.store.save("1", data("First", NOW + 60))
        self.store.unlink("1", "First")
        self.store.unlink("1", "Second")
        for table in ("accounts", "days", "hiscores", "devices", "users", "codes", "removed"):
            self.assertEqual(self.store.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0, table)
        with self.assertRaises(Refused):
            self.store.device(token)

    def test_one_summary_for_each_day(self):
        self.store.save("1", data(taken=NOW - 86_400, totalXp=5))
        self.store.save("1", data(taken=NOW - 60, totalXp=6))
        self.store.save("1", data(taken=NOW, totalXp=7))
        rows = self.store.db.execute("SELECT total_xp, xp FROM days ORDER BY day").fetchall()
        self.assertEqual([row["total_xp"] for row in rows], [5, 7])
        self.assertEqual(json.loads(rows[0]["xp"])["Attack"], 4364964)

    def test_a_failed_step_changes_nothing(self):
        self.store.save("1", data(totalLevel=1827))
        self.store._save_day = lambda *_: 1 / 0
        with self.assertRaises(ZeroDivisionError):
            self.store.save("1", data(taken=NOW, totalLevel=5))
        self.assertEqual(self.store.list("1")[0]["total_level"], 1827)


class WebTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = 1000.0
        self.store = Accounts(":memory:", lambda: NOW + self.now)
        self.public = TestClient(TestServer(public_app(self.store, lambda: self.now)))
        self.private = TestClient(TestServer(private_app(self.store, "host.example:123", "ab" * 32)))
        for client in (self.public, self.private):
            await client.start_server()
            self.addAsyncCleanup(client.close)

    async def link(self, discord="1"):
        answer = await (await self.private.post("/register", json={"discord": discord})).json()
        packed = answer["text"].removeprefix("OSRS1-")
        parts = json.loads(base64.urlsafe_b64decode(packed + "=" * (-len(packed) % 4)))
        self.assertEqual((parts["a"], parts["f"]), ("host.example:123", "ab" * 32))
        return (await (await self.public.post("/v1/pair", json={"code": parts["c"]})).json())["token"]

    async def send(self, token, body):
        self.now += 11
        return await self.public.post("/v1/snapshot", data=body, headers={"Authorization": f"Bearer {token}"})

    async def test_the_full_way(self):
        token = await self.link()
        answer = await self.send(token, gzip.compress(json.dumps(data()).encode()))
        self.assertEqual(await answer.json(), {"rsn": "Tester One", "new": True, "stored": True})
        accounts = await (await self.private.get("/accounts", params={"discord": "1"})).json()
        self.assertEqual([(a["rsn"], a["active"], a["type"], a["quests_finished"]) for a in accounts], [("Tester One", True, "ironman", 201)])
        self.assertEqual(await (await self.private.get("/accounts", params={"discord": "2"})).json(), [])

    async def test_says_what_is_wrong_with_the_address(self):
        for good in ("name.example.com", "name.example.com:12345", "10.0.0.2:28443"):
            self.assertIsNone(address_problem(good))
        for wrong, reason in {"": "is empty", "10.0.0.2": "needs a port", "https://name.example.com": "without https",
                              "name example": "must look like", "name.example.com:": "must be a number", "name.example.com:284434": "must be a number"}.items():
            self.assertIn(reason, address_problem(wrong), wrong)
            client = TestClient(TestServer(private_app(self.store, wrong, "ab" * 32)))
            await client.start_server()
            self.addAsyncCleanup(client.close)
            answer = await client.post("/register", json={"discord": "1"})
            self.assertEqual(answer.status, 503)
            self.assertIn(reason, (await answer.json())["error"])

    async def test_the_wiki_search(self):
        class Wiki:
            search = None

            def fresh(self):
                return self.search

            def find(self, question):
                self.question = question
                return [Hit("Kree'arra", "Drops", "text", 1.0, "monster")]

        wiki = Wiki()
        client = TestClient(TestServer(private_app(self.store, "", "", wiki=wiki)))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        self.assertEqual((await client.get("/search", params={"question": "x"})).status, 503)
        wiki.search = wiki
        answer = await (await client.get("/search", params={"question": "x" * 900})).json()
        self.assertEqual(answer, [{"title": "Kree'arra", "heading": "Drops", "text": "text", "link": "https://oldschool.runescape.wiki/w/Kree'arra"}])
        self.assertEqual(len(wiki.question), 300)
        self.assertEqual((await self.public.get("/search", params={"question": "x"})).status, 404)

    async def test_only_three_public_routes(self):
        for path in ("/accounts?discord=1", "/register", "/use", "/unlink", "/"):
            self.assertIn((await self.public.get(path)).status, (404, 405), path)
            self.assertIn((await self.public.post(path)).status, (404, 405), path)
        self.assertEqual((await self.public.get("/v1/health")).status, 200)

    async def test_refuses_strangers_and_damaged_or_large_data(self):
        good = gzip.compress(json.dumps(data()).encode())
        self.assertEqual((await self.send("wrong", good)).status, 401)
        self.assertEqual((await self.public.post("/v1/snapshot", data=good)).status, 401)
        token = await self.link()
        self.assertEqual((await self.send(token, good[:-20])).status, 400)
        self.assertEqual((await self.send(token, b"{}")).status, 400)
        self.assertEqual((await self.send(token, gzip.compress(b"[" * 500_000))).status, 400)
        self.assertEqual((await self.send(token, gzip.compress(b" " * (MAX_DATA * 50)))).status, 413)
        self.assertEqual((await self.send(token, io.BytesIO(b"x" * 1_500_000))).status, 413)
        self.assertEqual(self.store.list("1"), [])

    async def test_limits(self):
        token = await self.link()
        body = gzip.compress(json.dumps(data()).encode())
        self.assertEqual((await self.send(token, body)).status, 200)
        fast = await self.public.post("/v1/snapshot", data=body, headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(fast.status, 429)
        tries = [(await self.public.post("/v1/pair", json={"code": "guess"})).status for _ in range(31)]
        self.assertEqual((tries[0], tries[-1]), (403, 429))
        self.now += 601
        await self.link()

    async def test_the_certificate_stays_the_same_and_is_the_one_in_the_link_text(self):
        with tempfile.TemporaryDirectory() as folder:
            context, fingerprint = certificate(Path(folder) / "tls")
            self.assertEqual(certificate(Path(folder) / "tls")[1], fingerprint)
            self.assertEqual((Path(folder) / "tls/key.pem").stat().st_mode & 0o777, 0o600)
            server = TestServer(public_app(self.store), scheme="https")
            await server.start_server(ssl=context)
            self.addAsyncCleanup(server.close)
            from aiohttp import Fingerprint, ServerFingerprintMismatch
            async with ClientSession(connector=TCPConnector(ssl=Fingerprint(bytes.fromhex(fingerprint)))) as client:
                self.assertEqual((await client.get(server.make_url("/v1/health"))).status, 200)
            async with ClientSession(connector=TCPConnector(ssl=Fingerprint(b"0" * 32))) as client:
                with self.assertRaises(ServerFingerprintMismatch):
                    await client.get(server.make_url("/v1/health"))



class HiscoresTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = NOW
        self.asked = []
        self.answer = hiscores.read(HISCORES)
        self.store = Accounts(":memory:", lambda: self.now)
        self.store.save("1", data())
        self.client = TestClient(TestServer(private_app(self.store, "", "", self.ask)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def ask(self, rsn):
        self.asked.append(rsn)
        await asyncio.sleep(0.01)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    async def kills(self, **query):
        response = await self.client.get("/kills", params={"discord": "1", **query})
        return response.status, await response.json()

    def test_reads_the_real_format(self):
        found = hiscores.read(HISCORES)
        # Few kills have no rank (-1), but they count.
        self.assertEqual(found["kills"], {"Barrows Chests": 250, "Chambers of Xeric": 1, "Vorkath": 60, "Zulrah": 3})
        self.assertEqual(found["clues"], {"all": 40, "hard": 40})
        self.assertEqual((found["rifts"], found["collections"]), (55, 120))
        for wrong in ("", "<html>", "[]", '{"activities": 5}'):
            with self.assertRaises(hiscores.NoAnswer):
                hiscores.read(wrong)

    async def test_asks_only_when_needed_and_one_time_each_day(self):
        self.assertEqual(self.asked, [])
        answers = await asyncio.gather(self.kills(), self.kills(rsn="tester one"))
        self.assertEqual([a[1]["data"]["kills"]["Vorkath"] for a in answers], [60, 60])
        self.now += 23 * 3600
        await self.kills()
        self.assertEqual(self.asked, ["Tester One"])
        self.now += 3600
        await self.kills()
        self.assertEqual(len(self.asked), 2)

    async def test_a_problem_keeps_the_old_kills(self):
        await self.kills()
        self.now += 2 * 86_400
        self.answer = hiscores.NoAnswer("the hiscores do not answer")
        _, answer = await self.kills()
        self.assertEqual((answer["asked"], answer["problem"]), (NOW, "the hiscores do not answer"))
        self.assertEqual(answer["data"]["kills"]["Zulrah"], 3)

    async def test_not_on_the_hiscores_and_not_your_account(self):
        self.answer = None
        self.assertEqual((await self.kills())[1], {"rsn": "Tester One", "asked": NOW, "data": None, "problem": None})
        self.assertEqual((await self.kills(discord="2", rsn="Tester One"))[0], 404)
        self.assertEqual((await self.kills(discord="2"))[0], 404)
        self.assertEqual(len(self.asked), 1)

    async def test_the_request(self):
        async def page(request):
            names.append(request.query["player"])
            return {"No One": web.Response(status=404), "Busy": web.Response(status=503)}.get(names[-1]) or web.Response(text=HISCORES)
        names = []
        app = web.Application()
        app.router.add_get("/", page)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        url = str(server.make_url("/"))
        self.assertEqual((await hiscores.fetch("A & b", url))["rifts"], 55)
        self.assertEqual(names, ["A & b"])
        self.assertIsNone(await hiscores.fetch("No One", url))
        with self.assertRaises(hiscores.NoAnswer):
            await hiscores.fetch("Busy", url)
        with self.assertRaises(hiscores.NoAnswer):
            await hiscores.fetch("x", "http://127.0.0.1:1/")


if __name__ == "__main__":
    unittest.main()
