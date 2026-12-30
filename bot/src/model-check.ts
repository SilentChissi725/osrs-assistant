/** Runs the model server with "--version", in the same way as the container starts it. For tests/test_image.sh. */
import { spawnSync } from "node:child_process";
import { GID, modelService, UID } from "./services.js";

const { command, env, cwd } = modelService(process.env);
const result = spawnSync(command, ["--version"], { env, cwd, uid: UID, gid: GID, encoding: "utf8" });
console.log(result.error?.message ?? `${result.stdout}${result.stderr}`);
process.exit(result.status ?? 1);
