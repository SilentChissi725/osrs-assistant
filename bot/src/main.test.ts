import { mkdtemp, readdir } from "node:fs/promises";
import assert from "node:assert/strict";
import { mkdtempSync, utimesSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { readConfig } from "./config.js";
import { beat, isAlive } from "./heartbeat.js";
import { llmState } from "./llm.js";
import { priceStatus, priceText } from "./prices.js";
import { answerProblem } from "./problems.js";
import { askForUpdate, foundText, wikiStatus, wikiText } from "./wiki.js";
import { statusText } from "./status.js";

const good = { DISCORD_TOKEN: "secret-value", DISCORD_GUILD_ID: "1234567890123456789" };

test("accepts good settings and removes spaces around them", () => {
  const result = readConfig({ ...good, DISCORD_TOKEN: " secret-value ", LLM_URL: "http://x:1/", APP_VERSION: "" });
  assert.deepEqual(result, {
    config: { token: "secret-value", guildId: good.DISCORD_GUILD_ID, ownerId: "", llmUrl: "http://x:1", version: "dev" },
  });
});

test("reports all bad settings at the same time, without their values", () => {
  const result = readConfig({ DISCORD_TOKEN: "secret value", DISCORD_GUILD_ID: "abc", LLM_URL: "nonsense" });
  assert.ok("problems" in result);
  assert.equal(result.problems.length, 3);
  assert.doesNotMatch(result.problems.join(), /secret value|abc|nonsense/);
});

test("reads the state of the language model", async () => {
  let code = 200;
  const server = createServer((_, response) => response.writeHead(code).end("{}")).listen(0, "127.0.0.1");
  await new Promise((resolve) => server.once("listening", resolve));
  const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  assert.equal(await llmState(url), "ready");
  code = 503;
  assert.equal(await llmState(url), "loading");
  code = 404;
  assert.equal(await llmState(url), "offline");
  server.closeAllConnections();
  await new Promise((resolve) => server.close(resolve));
  assert.equal(await llmState(url), "offline");
});

test("the status tells the user what to do if the model is offline", () => {
  const text = statusText("offline", undefined, "➖ Account: none", undefined, "abc1234", new Date(5_000));
  assert.match(text, /container log/);
  assert.match(text, /abc1234/);
  assert.match(text, /<t:5:R>/);
});

test("the health check fails when the bot was silent for 2 minutes", () => {
  const file = join(mkdtempSync(join(tmpdir(), "beat-")), "alive");
  assert.equal(isAlive(file), false);
  beat(file);
  assert.equal(isAlive(file), true);
  utimesSync(file, new Date(), new Date(Date.now() - 121_000));
  assert.equal(isAlive(file), false);
});

test("the status shows the age of the price log, and a problem", async () => {
  const good = { checked: 0, newest_hour: 36_000, hours: 2184, missing: 0, problem: null };
  const now = 36_000 + 2 * 3_600;
  assert.equal(priceText(good, now), "✅ Prices: 2,184 hours in the log, newest <t:39600:R>");
  assert.match(priceText({ ...good, missing: 1500 }, now), /^✅.*1,500 hours are not there yet$/);
  assert.match(priceText({ ...good, missing: 1 }, now), /1 hour is not there yet$/);
  assert.match(priceText(good, now + 3 * 3_600), /^⚠️/);
  assert.match(priceText({ ...good, newest_hour: null, problem: "the field is empty" }, now), /^❌.*the field is empty$/);
  assert.match(priceText(await priceStatus("/does/not/exist"), now), /^⏳/);
});

test("the log explains a command that a second program answered", () => {
  const taken = Object.assign(new Error("Unknown interaction"), { code: 10062 });
  assert.match(answerProblem("status", taken), /^\/status failed: Unknown interaction\. .*same bot token/);
  assert.equal(answerProblem("status", new Error("no internet")), "/status failed: no internet");
});

test("the status shows the age and the progress of the wiki copy", async () => {
  const good = { pages: 36470, checked: 1000, changed: 143, work: null, problem: null };
  assert.equal(wikiText(good, 2000), "✅ Wiki: 36,470 pages, checked <t:1000:R> (143 new or changed)");
  assert.match(wikiText(good, 1000 + 9 * 86_400), /^⚠️/);
  assert.match(wikiText({ ...good, checked: null, changed: null, work: { step: "pages", done: 50, all: 3400 } }), /^⏳.*not checked yet\. Now I download changes: 50 of 3,400$/);
  assert.match(wikiText({ ...good, work: { step: "list", done: 0, all: null } }, 2000), /^✅.*Now I look for changes$/);
  assert.match(wikiText({ ...good, problem: "the wiki is busy" }, 2000), /^⚠️.*Problem: the wiki is busy$/);
  assert.match(wikiText(await wikiStatus("/does/not/exist")), /^⏳/);
  const folder = await mkdtemp(`${tmpdir()}/wiki-`);
  await askForUpdate(folder);
  assert.deepEqual(await readdir(folder), ["update-now"]);
});

test("the owner ID is optional, and a wrong one gives nobody the commands of the owner", () => {
  const base = { DISCORD_TOKEN: "x", DISCORD_GUILD_ID: "1".repeat(18) };
  const owner = (OWNER_ID?: string) => {
    const result = readConfig({ ...base, ...(OWNER_ID !== undefined && { OWNER_ID }) });
    return "config" in result ? result.config.ownerId : "problem";
  };
  assert.deepEqual([owner(` ${"2".repeat(18)} `), owner("my name"), owner()], ["2".repeat(18), "", ""]);
});

test("the search result shows each page one time and fits in one message", () => {
  const part = (title: string, heading: string) => ({ title, heading, text: "a *b* `c`\nd ".repeat(100), link: `https://example.org/${title}` });
  const text = foundText("vork gear", [part("Vorkath/Strategies", "Equipment"), part("Vorkath/Strategies", "Other"), ...Array.from({ length: 4 }, (_, i) => part(`Page ${i}`, "x".repeat(80)))]);
  assert.match(text, /1\. \[Vorkath\/Strategies\]\(<https:\/\/example\.org\/Vorkath\/Strategies>\) › Equipment\n> a b c · d/);
  assert.doesNotMatch(text, /Other/);
  assert.match(text, /5\. \[Page 3\]/);
  assert.ok(text.length <= 2000);
  assert.match(foundText("x", []), /nothing/);
});
