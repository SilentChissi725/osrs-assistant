/** First program of the container. It checks the settings, prepares the data folder and starts the other programs. */
import { execFileSync } from "node:child_process";
import { mkdirSync, statSync } from "node:fs";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { LOCAL_LLM_URL, readConfig } from "./config.js";
import { botService, modelService } from "./services.js";
import { Supervisor } from "./supervisor.js";

// "nobody" and "users": the normal owner of files on Unraid. The programs do not run as root.
const UID = 99;
const GID = 100;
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
supervisor.start({ ...botService(process.env, dirname(fileURLToPath(import.meta.url))), ...user });
