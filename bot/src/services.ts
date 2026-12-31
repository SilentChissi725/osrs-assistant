import type { Service } from "./supervisor.js";

// "nobody" and "users": the normal owner of files on Unraid. The programs do not run as root.
export const UID = 99;
export const GID = 100;

export const PRICES = "/data/Prices";
export const ACCOUNTS = "/data/Accounts";
export const WIKI = "/data/Wiki";

const MODEL_DIRECTORY = "/app";

const PRIVATE_PREFIXES = ["DISCORD_", "OWNER_", "WIKI_", "PUBLIC_"];

/** The model server gets no Discord settings, because it does not need them. */
export function modelEnvironment(env: NodeJS.ProcessEnv): NodeJS.ProcessEnv {
  const result: NodeJS.ProcessEnv = {};
  for (const [name, value] of Object.entries(env)) {
    if (!PRIVATE_PREFIXES.some((prefix) => name.startsWith(prefix))) result[name] = value;
  }
  // The base image sets these. The command below gives the correct values.
  delete result.LLAMA_ARG_HOST;
  delete result.LLAMA_ARG_PORT;
  // The model server has its libraries next to it, and the official image finds them only from that folder.
  result.LD_LIBRARY_PATH = [MODEL_DIRECTORY, env.LD_LIBRARY_PATH].filter(Boolean).join(":");
  result.HOME = "/tmp";
  result.LLAMA_CACHE = "/data/Models";
  return result;
}

export function modelService(env: NodeJS.ProcessEnv): Service {
  return {
    name: "model",
    command: `${MODEL_DIRECTORY}/llama-server`,
    cwd: MODEL_DIRECTORY,
    // 127.0.0.1: only programs in this container can reach the model.
    // --fit off: stop with a clear error if the model does not fit on the GPU.
    args: (
      "--alias osrs --host 127.0.0.1 --port 8080 -np 1 -ngl all --fit off --reasoning off --no-mmproj"
    ).split(" "),
    env: modelEnvironment(env),
  };
}

/** The price log and the wiki copy. They get the contact for the wiki, but no Discord settings. */
export function wikiService(name: "prices" | "wiki", env: NodeJS.ProcessEnv): Service {
  return {
    name,
    command: "/usr/bin/python3",
    args: ["-m", name],
    cwd: "/opt/osrs/wiki-sync",
    env: {
      PATH: env.PATH,
      HOME: "/tmp",
      PYTHONPATH: "/opt/osrs/python",
      APP_VERSION: env.APP_VERSION,
      WIKI_CONTACT: env.WIKI_CONTACT,
      PRICES_FOLDER: PRICES,
      WIKI_FOLDER: WIKI,
    },
  };
}

/** The account data. It is the only program that other computers can reach, so it gets no secrets. */
export function accountsService(env: NodeJS.ProcessEnv): Service {
  return {
    name: "accounts",
    command: "/usr/bin/python3",
    args: ["-m", "accounts"],
    cwd: "/opt/osrs/api",
    env: {
      PATH: env.PATH,
      HOME: "/tmp",
      PYTHONPATH: "/opt/osrs/python:/opt/osrs/wiki-sync", // the wiki search is in wiki-sync/search
      WIKI_FOLDER: WIKI,
      PUBLIC_ADDRESS: env.PUBLIC_ADDRESS,
      ACCOUNTS_FOLDER: ACCOUNTS,
    },
  };
}

/** The assistant: plans, looks things up and writes the answer. It gets no secrets. */
export function assistantService(env: NodeJS.ProcessEnv): Service {
  return {
    name: "assistant",
    command: "/usr/bin/python3",
    args: ["-m", "assistant"],
    cwd: "/opt/osrs/api",
    env: {
      PATH: env.PATH,
      HOME: "/tmp",
      PYTHONPATH: "/opt/osrs/python:/opt/osrs/wiki-sync",
      WIKI_FOLDER: WIKI,
      PRICES_FOLDER: PRICES,
      LLM_URL: env.LLM_URL,
    },
  };
}

export function botService(env: NodeJS.ProcessEnv, directory: string): Service {
  return { name: "bot", command: process.execPath, args: [`${directory}/main.js`], env: { ...env, HOME: "/tmp" } };
}
