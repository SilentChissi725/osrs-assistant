import assert from "node:assert/strict";
import { test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { accountsService, assistantService, modelEnvironment, modelService, wikiService } from "./services.js";
import { FATAL_EXIT, Supervisor, type Service } from "./supervisor.js";

const program = (name: string, code: string): Service => ({
  name,
  command: process.execPath,
  args: ["-e", code],
  env: { PATH: process.env.PATH },
});
const fast = { firstDelayMs: 20, maxDelayMs: 80, stableMs: 60_000, killMs: 300 };

async function until(condition: () => boolean, ms = 8_000): Promise<void> {
  const end = Date.now() + ms;
  while (!condition()) {
    assert.ok(Date.now() < end, "waited too long");
    await sleep(10);
  }
}

test("starts a program again and does not touch the other one", async () => {
  const lines: string[] = [];
  const supervisor = new Supervisor((l) => lines.push(l), fast);
  supervisor.start(program("steady", "console.log('hello'); setInterval(() => {}, 1000)"));
  supervisor.start(program("broken", "process.exit(3)"));
  const count = (text: string) => lines.filter((l) => l.includes(text)).length;
  await until(() => count("[broken] stopped (code 3)") >= 3 && count("[steady] hello") === 1);
  await supervisor.stop();
  const total = lines.length;
  await sleep(200);
  assert.equal(count("[steady] hello"), 1);
  assert.equal(lines.length, total, "nothing starts after the stop");
});

test("does not repeat a program that needs help from the owner", async () => {
  const lines: string[] = [];
  const supervisor = new Supervisor((l) => lines.push(l), fast);
  supervisor.start(program("bot", `console.error('bad token'); process.exit(${FATAL_EXIT})`));
  await until(() => lines.some((l) => l.includes("restart the container")));
  await sleep(200);
  assert.equal(lines.filter((l) => l === "[bot] bad token").length, 1);
  await supervisor.stop();
});

test("continues if a program does not exist", async () => {
  const lines: string[] = [];
  const supervisor = new Supervisor((l) => lines.push(l), fast);
  supervisor.start({ ...program("model", ""), command: "/does/not/exist" });
  await until(() => lines.filter((l) => l.includes("ENOENT")).length >= 2);
  await supervisor.stop();
});

test("stops a program that ignores the stop signal", async () => {
  const lines: string[] = [];
  const supervisor = new Supervisor((l) => lines.push(l), fast);
  supervisor.start(program("stubborn", "process.on('SIGTERM', () => {}); console.log('up'); setInterval(() => {}, 1000)"));
  await until(() => lines.includes("[stubborn] up"));
  const start = Date.now();
  await supervisor.stop();
  assert.ok(Date.now() - start < 3_000);
});

test("the model gets its own settings but no Discord settings", () => {
  const env = {
    DISCORD_TOKEN: "x", DISCORD_GUILD_ID: "x", OWNER_ID: "x", WIKI_CONTACT: "x",
    LLAMA_ARG_HOST: "0.0.0.0", LLAMA_ARG_HF_REPO: "model", LD_LIBRARY_PATH: "/cuda", NVIDIA_VISIBLE_DEVICES: "GPU",
  };
  assert.deepEqual(modelEnvironment(env), {
    LLAMA_ARG_HF_REPO: "model", LD_LIBRARY_PATH: "/app:/cuda", NVIDIA_VISIBLE_DEVICES: "GPU",
    HOME: "/tmp", LLAMA_CACHE: "/data/Models",
  });
  assert.equal(modelService(env).cwd, "/app");
  assert.match(modelService(env).args.join(" "), /--host 127\.0\.0\.1/);
});

test("the price log gets the contact but no Discord settings", () => {
  const names = Object.keys(wikiService("prices", { DISCORD_TOKEN: "x", OWNER_ID: "x", WIKI_CONTACT: "me", PATH: "/bin" }).env);
  assert.ok(names.includes("WIKI_CONTACT"));
  assert.ok(!names.some((name) => /DISCORD|OWNER/.test(name)));
});

test("the assistant gets no secrets", () => {
  const names = Object.keys(assistantService({ DISCORD_TOKEN: "x", OWNER_ID: "x", WIKI_CONTACT: "x", PUBLIC_ADDRESS: "x" }).env);
  assert.ok(!names.some((name) => /DISCORD|OWNER|CONTACT|PUBLIC/.test(name)));
});

test("the account service gets its address but no secrets", () => {
  const names = Object.keys(accountsService({ DISCORD_TOKEN: "x", OWNER_ID: "x", WIKI_CONTACT: "x", PUBLIC_ADDRESS: "a:1" }).env);
  assert.ok(names.includes("PUBLIC_ADDRESS"));
  assert.ok(!names.some((name) => /DISCORD|OWNER|CONTACT/.test(name)));
});
