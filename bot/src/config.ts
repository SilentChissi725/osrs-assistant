export interface Config {
  token: string;
  guildId: string;
  /** Discord ID of the owner. Empty: nobody can use the commands for the owner. */
  ownerId: string;
  llmUrl: string;
  version: string;
}

/** The model server in this container. */
export const LOCAL_LLM_URL = "http://127.0.0.1:8080";

const DISCORD_ID = /^\d{17,20}$/;

/** Reads the settings of the container. Messages never contain the value of a setting. */
export function readConfig(env: NodeJS.ProcessEnv): { config: Config } | { problems: string[] } {
  const value = (name: string) => (env[name] ?? "").trim();
  const problems: string[] = [];

  const token = value("DISCORD_TOKEN");
  if (!token) problems.push("DISCORD_TOKEN is empty. Paste the bot token.");
  else if (/\s/.test(token)) problems.push("DISCORD_TOKEN contains a space. Paste only the token.");

  const guildId = value("DISCORD_GUILD_ID");
  if (!DISCORD_ID.test(guildId)) problems.push("DISCORD_GUILD_ID must be the server ID: 17 to 20 digits.");

  const llmUrl = value("LLM_URL") || LOCAL_LLM_URL;
  if (!/^https?:$/.test(URL.canParse(llmUrl) ? new URL(llmUrl).protocol : "")) {
    problems.push("LLM_URL must start with http:// or https://");
  }

  if (problems.length) return { problems };
  return { config: { token, guildId, ownerId: DISCORD_ID.test(value("OWNER_ID")) ? value("OWNER_ID") : "", llmUrl: llmUrl.replace(/\/+$/, ""), version: value("APP_VERSION") || "dev" } };
}
