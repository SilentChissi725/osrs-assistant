import assert from "node:assert/strict";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { test } from "node:test";
import { type Account, AccountProblem, accounts, accountText, listText, registerText, unlink } from "./accounts.js";
import { COMMANDS } from "./commands.js";

const account: Account = {
  rsn: "Tester One", active: true, taken: 100, uploader_seen: 160, type: "hardcore_ironman",
  total_level: 1827, combat_level: 108, quests_finished: 201, bank_seen: null,
};

test("the register text has the link text and fits in one Discord message", () => {
  const text = registerText({ text: "OSRS1-" + "x".repeat(260), seconds: 600 }, 1000);
  assert.match(text, /```\nOSRS1-x+\n```/);
  assert.match(text, /<t:1600:R>/);
  assert.ok(text.length < 2000, String(text.length));
});

test("the account list says what is absent", () => {
  const text = listText([account, { ...account, rsn: "Alt", active: false, type: "normal", bank_seen: 90, quests_finished: null }]);
  assert.match(text, /▶️ \*\*Tester One\*\* \(hardcore ironman\)/);
  assert.match(text, /bank not known: open it one time/);
  assert.match(text, /▫️ \*\*Alt\*\*\n.*unknown quests/);
  assert.match(listText([]), /\/register/);
  assert.match(accountText([]), /none linked/);
  assert.match(accountText([account]), /✅ Account: Tester One/);
  assert.match(accountText(undefined), /❌/);
});

test("a refusal of the account service gives its text to the player", async () => {
  const server = createServer((request, response) => {
    response.statusCode = request.method === "POST" ? 404 : 200;
    response.end(request.method === "POST" ? '{"error":"You have no linked account with that name."}' : "[]");
  }).listen(0, "127.0.0.1");
  await new Promise((resolve) => server.once("listening", resolve));
  const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  await assert.rejects(unlink("1", "x", url), (error) => error instanceof AccountProblem && /no linked account/.test(error.message));
  assert.deepEqual(await accounts("1", url), []);
  server.close();
  await assert.rejects(accounts("1", "http://127.0.0.1:1"), AccountProblem);
});

test("Discord accepts the texts of the commands", () => {
  const check = (item: { name: string; description?: string; options?: readonly unknown[] }) => {
    assert.match(item.name, /^[a-z]{1,32}$/);
    assert.ok(item.description && item.description.length <= 100, item.name);
    for (const option of item.options ?? []) check(option as typeof item);
  };
  for (const command of COMMANDS) check(command as Parameters<typeof check>[0]);
});
