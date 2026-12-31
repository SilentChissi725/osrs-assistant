/** First program of the container. It checks the settings, prepares the data folder and starts the other programs. */
import { execFileSync } from "node:child_process";
import { chmodSync, chownSync, mkdirSync, statSync } from "node:fs";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { LOCAL_LLM_URL, readConfig } from "./config.js";
import { ACCOUNTS, accountsService, assistantService, botService, GID, modelService, PRICES, UID, WIKI, wikiService } from "./services.js";
import { Supervisor } from "./supervisor.js";

const MODELS = "/data/Models";

const result = readConfig(process.env);
if ("problems" in result) {
  console.error("The container cannot start. Edit the container in Unraid and correct these settings:");
  for (const problem of result.problems) console.error(`- ${problem}`);
  process.exit(1);
}

const supervisor = new Supervisor((line) => console.log(line));
for (const signal of ["SIGINT", "SIGTERM"] as const) {
  process.on(signal, () => void supervisor.stop().then(() => process.exit(0)));
}

console.log(`OSRS Assistant, version ${result.config.version}`);
const user = { uid: UID, gid: GID };
if (result.config.llmUrl === LOCAL_LLM_URL) {
  mkdirSync(MODELS, { recursive: true });
  // Models from the first installation belong to root. Correct that one time.
  if (statSync(MODELS).uid !== UID) execFileSync("chown", ["-R", `${UID}:${GID}`, MODELS]);
  supervisor.start({ ...modelService(process.env), ...user });
} else {
  console.log("LLM_URL is set, so the model in this container does not start.");
}
for (const folder of [PRICES, ACCOUNTS, WIKI]) {
  mkdirSync(folder, { recursive: true });
  if (statSync(folder).uid !== UID) chownSync(folder, UID, GID);
}
chmodSync(ACCOUNTS, 0o700); // player data and the key of the upload server
supervisor.start({ ...accountsService(process.env), ...user });
supervisor.start({ ...assistantService(process.env), ...user });
supervisor.start({ ...wikiService("prices", process.env), ...user });
supervisor.start({ ...wikiService("wiki", process.env), ...user });
supervisor.start({ ...botService(process.env, dirname(fileURLToPath(import.meta.url))), ...user });
