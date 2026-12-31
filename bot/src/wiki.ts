import { readFile, writeFile } from "node:fs/promises";
import type { Found } from "./accounts.js";
import { WIKI } from "./services.js";

/** Written by wiki-sync/wiki/sync.py. Times are in seconds. */
export interface WikiStatus {
  pages: number;
  checked: number | null;
  changed: number | null;
  work: { step: "list" | "pages" | "search"; done: number; all: number | null } | null;
  problem: string | null;
}

export async function wikiStatus(folder = WIKI): Promise<WikiStatus | undefined> {
  try {
    return JSON.parse(await readFile(`${folder}/status.json`, "utf8")) as WikiStatus;
  } catch {
    return undefined;
  }
}

const number = (value: number) => value.toLocaleString("en-US");
/** A check each week. After that comes one day for problems. */
const OLD = 8 * 86_400;

export function wikiText(status: WikiStatus | undefined, now = Date.now() / 1000): string {
  if (!status) return "⏳ Wiki: the copy starts";
  const { pages, checked, changed, work, problem } = status;
  const doing = !work ? "" : work.step === "search" ? ". Now I prepare the search" : work.all === null ? ". Now I look for changes" : `. Now I download changes: ${number(work.done)} of ${number(work.all)}`;
  const trouble = problem ? `. Problem: ${problem}` : "";
  if (checked === null) return `${problem ? "⚠️" : "⏳"} Wiki: ${number(pages)} pages, not checked yet${doing}${trouble}`;
  const mark = problem || now - checked > OLD ? "⚠️" : "✅";
  return `${mark} Wiki: ${number(pages)} pages, checked <t:${checked}:R> (${number(changed ?? 0)} new or changed)${doing}${trouble}`;
}

/** The wiki program looks for this file one time each minute. */
export async function askForUpdate(folder = WIKI): Promise<void> {
  await writeFile(`${folder}/update-now`, "");
}

/** The pages that the search found, each with the start of its best part. */
export function foundText(question: string, found: Found[]): string {
  if (!found.length) return `I found nothing in the wiki copy for "${question}".`;
  const lines = [`**Wiki pages for:** ${question}`];
  const seen = new Set<string>();
  for (const { title, heading, text, link } of found) {
    if (seen.has(title)) continue;
    seen.add(title);
    const start = text.replaceAll("\n", " · ").replace(/[*_`~|\\]/g, "");
    lines.push(`${seen.size}. [${title}](<${link}>)${heading ? ` › ${heading}` : ""}\n> ${start.length > 220 ? `${start.slice(0, 220)}…` : start}`);
  }
  return lines.join("\n").slice(0, 2000);
}
