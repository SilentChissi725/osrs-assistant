import type { Service } from "./supervisor.js";

const PRIVATE_PREFIXES = ["DISCORD_", "OWNER_", "WIKI_"];

/** The model server gets no Discord settings, because it does not need them. */
export function modelEnvironment(env: NodeJS.ProcessEnv): NodeJS.ProcessEnv {
  const result: NodeJS.ProcessEnv = {};
  for (const [name, value] of Object.entries(env)) {
    if (!PRIVATE_PREFIXES.some((prefix) => name.startsWith(prefix))) result[name] = value;
  }
  // The base image sets these. The command below gives the correct values.
  delete result.LLAMA_ARG_HOST;
  delete result.LLAMA_ARG_PORT;
  result.HOME = "/tmp";
  result.LLAMA_CACHE = "/data/Models";
  return result;
}

export function modelService(env: NodeJS.ProcessEnv): Service {
  return {
    name: "model",
    command: "/app/llama-server",
    // 127.0.0.1: only programs in this container can reach the model.
    // --fit off: stop with a clear error if the model does not fit on the GPU.
    args: (
      "--alias osrs --host 127.0.0.1 --port 8080 -np 1 -ngl all --fit off --reasoning off --no-mmproj"
    ).split(" "),
    env: modelEnvironment(env),
  };
}

export function botService(env: NodeJS.ProcessEnv, directory: string): Service {
  return { name: "bot", command: process.execPath, args: [`${directory}/main.js`], env: { ...env, HOME: "/tmp" } };
}
