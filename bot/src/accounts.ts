/** Questions to the account service (api/accounts), which runs in the same container. */
const ACCOUNTS_URL = "http://127.0.0.1:8090";
const UPLOADER = "https://github.com/SilentChissi725/osrs-assistant/releases/latest/download/OSRS-Uploader.exe";

/** Written by api/accounts/store.py. Times are in seconds. */
export interface Account {
  rsn: string;
  active: boolean;
  taken: number;
  type: string | null;
  total_level: number | null;
  combat_level: number | null;
  quests_finished: number | null;
  bank_seen: number | null;
}

export interface Kills {
  rsn: string;
  asked: number | null;
  data: { kills: Record<string, number>; clues: Record<string, number>; rifts: number; collections: number } | null;
  problem: string | null;
}

/** The text is for the player. */
export class AccountProblem extends Error {}

async function ask<T>(path: string, body?: object, baseUrl = ACCOUNTS_URL): Promise<T> {
  let response: Response;
  try {
    response = await fetch(baseUrl + path, {
      signal: AbortSignal.timeout(20_000) /* the hiscores can be slow */,
      ...(body && { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } }),
    });
  } catch {
    throw new AccountProblem("The account service does not answer. Try again in a minute.");
  }
  const answer = (await response.json()) as T & { error?: string };
  if (!response.ok) throw new AccountProblem(answer.error ?? "The account service has a problem.");
  return answer;
}

export const register = (discord: string, url?: string) => ask<{ text: string; seconds: number }>("/register", { discord }, url);
export const accounts = (discord: string, url?: string) => ask<Account[]>(`/accounts?discord=${encodeURIComponent(discord)}`, undefined, url);
export const kills = (discord: string, rsn: string | null, url?: string) =>
  ask<Kills>(`/kills?${new URLSearchParams({ discord, rsn: rsn ?? "" })}`, undefined, url);
export interface Found {
  title: string;
  heading: string;
  text: string;
  link: string;
}
export const searchWiki = (question: string, url?: string) => ask<Found[]>(`/search?${new URLSearchParams({ question })}`, undefined, url);
export const use = (discord: string, rsn: string | null, url?: string) => ask("/use", { discord, rsn }, url);
export const unlink = (discord: string, rsn: string, url?: string) => ask("/unlink", { discord, rsn }, url);

export function registerText(link: { text: string; seconds: number }, now = Date.now() / 1000): string {
  return [
    "**Link your RuneScape account** (on the Windows PC where you play)",
    "1. In RuneLite, open the **Plugin Hub**, install **Account Data Exporter** and log in to the game. Open your bank one time.",
    `2. Download [OSRS-Uploader.exe](<${UPLOADER}>), put it in a folder where it can stay, and start it. Windows can warn you because the program is not signed: click **More info**, then **Run anyway**.`,
    "3. Copy this text:",
    `\`\`\`\n${link.text}\n\`\`\``,
    "4. Click the uploader icon next to the clock, then **Link with the text I copied in Discord**.",
    `The text works one time and stops <t:${Math.floor(now + link.seconds)}:R>. Do not give it to other people: their game account would be linked to you.`,
  ].join("\n");
}

const NOT_LINKED = "No account is linked. Use `/register`";
const number = (value: number | null) => value?.toLocaleString("en-US") ?? "unknown";

export function listText(list: Account[]): string {
  if (!list.length) return NOT_LINKED;
  const lines = list.map((a) =>
    [
      `${a.active ? "▶️" : "▫️"} **${a.rsn}**${a.type && a.type !== "normal" ? ` (${a.type.replaceAll("_", " ")})` : ""}`,
      `total level ${number(a.total_level)}, combat ${number(a.combat_level)}, ${number(a.quests_finished)} quests finished`,
      `data from <t:${a.taken}:R>, bank ${a.bank_seen ? `from <t:${a.bank_seen}:R>` : "not known: open it one time in the game"}`,
    ].join("\n   "),
  );
  if (list.length > 1) lines.push("▶️ is the account that I use for answers. Change it with `/account use`");
  return lines.join("\n");
}

export function killsText({ rsn, asked, data, problem }: Kills): string {
  if (asked === null) return `⚠️ I cannot get the kills of **${rsn}** now: ${problem ?? "no answer"}. Try again later.`;
  const from = `From the official hiscores, <t:${asked}:R>. I ask them at most one time each day.`;
  if (!data) return `**${rsn}** is not on the official hiscores.\n${from}`;
  const list = Object.entries(data.kills).sort(([, a], [, b]) => b - a).map(([name, count]) => `${name}: **${number(count)}**`);
  const clues = Object.entries(data.clues).filter(([name]) => name !== "all").map(([name, count]) => `${number(count)} ${name}`);
  const lines = [
    `**Bosses and raids of ${rsn}**`,
    list.join("\n") || "No kills known",
    `Clue scrolls: ${clues.join(", ") || "none known"}`,
    `Guardians of the Rift: ${number(data.rifts)}. Collection log: ${number(data.collections)}`,
    problem ? `⚠️ ${from} The newest try failed: ${problem}` : from,
  ];
  return lines.join("\n");
}

/** One line for /status. */
export function accountText(list: Account[] | undefined): string {
  if (!list) return "❌ Account: the account service does not answer";
  const active = list.find((account) => account.active);
  return active ? `✅ Account: ${active.rsn}, data from <t:${active.taken}:R>` : `➖ Account: none linked. Use \`/register\``;
}
