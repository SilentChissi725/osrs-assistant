import assert from "node:assert/strict";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { test } from "node:test";
import { answerText, askAssistant, progressText } from "./ask.js";
import { VoicePresence } from "./presence.js";

test("shows each step and gives the answer, also if a line comes in two pieces", async () => {
  let asked = "";
  const server = createServer(async (request, response) => {
    for await (const bytes of request) asked += bytes;
    response.write('{"step":"Reading: Vorkath"}\n{"text":"Use"}\n{"answer":"Use a cross');
    setTimeout(() => response.end('bow – für dich","sources":[],"seconds":9.6}\n'), 30);
  }).listen(0, "127.0.0.1");
  await new Promise((done) => server.once("listening", done));
  const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  const steps: string[] = [];
  const reply = await askAssistant("1", "vorkatn?", async (p) => void steps.push(progressText("vorkatn?", p)), 5, url);
  assert.deepEqual(JSON.parse(asked), { discord: "1", question: "vorkatn?", voice_since: 5 });
  assert.deepEqual(steps, ["🔎 Reading: Vorkath…", "> vorkatn?\nUse ✍️"]);
  assert.equal(reply.answer, "Use a crossbow – für dich");
  server.closeAllConnections();
  await new Promise((done) => server.close(done));
  assert.match((await askAssistant("1", "x", async () => undefined, undefined, url)).error ?? "", /does not answer/);
});

test("a long answer becomes more messages, and nothing is lost", () => {
  const lines = Array.from({ length: 60 }, (_, i) => `Line ${i} ${"word ".repeat(12)}`.trim());
  const messages = answerText("best   setup\nfor vorkath", {
    answer: `${lines.join("\n")}\n${"z".repeat(4500)}`, seconds: 12.4,
    sources: [{ title: "Vorkath/Strategies", link: "https://oldschool.runescape.wiki/w/Vorkath/Strategies" }],
  });
  assert.ok(messages.every((m) => m.length > 0 && m.length <= 2000));
  assert.ok(messages[0]?.startsWith("> best setup for vorkath\nLine 0"));
  assert.equal(messages.join("").match(/z/g)?.length, 4500);
  for (const line of lines) assert.ok(messages.some((m) => m.includes(line)));
  assert.match(messages.at(-1) ?? "", /\[Vorkath\/Strategies\]\(<https.*CC BY-NC-SA 3\.0.*12 s/);
  assert.match(answerText("x", { error: "Still starting." })[0] ?? "", /⚠️ Still starting\./);
});

test("a text that is not finished fits in one message", () => {
  assert.ok(progressText("q".repeat(1000), { text: "a".repeat(5000) }).length <= 2000);
});

test("the conversation in a voice channel starts when the player comes in", () => {
  const voice = new VoicePresence(1_000);
  assert.equal(voice.since("1", false), undefined);
  assert.equal(voice.since("1", true), 1); // he was there before the bot started
  voice.update("1", null, "a", 50_000);
  voice.update("1", "a", "b", 90_000); // a different channel, the same visit
  assert.equal(voice.since("1", true), 50);
  voice.update("1", "b", null);
  voice.update("1", null, "a", 200_000);
  assert.equal(voice.since("1", true), 200);
});
