import { readFile } from "node:fs/promises";
import { PRICES } from "./services.js";

/** Written by wiki-sync/prices/log.py. Times are in seconds. */
export interface PriceStatus {
  checked: number;
  newest_hour: number | null;
  hours: number;
  missing: number;
  problem: string | null;
}

export async function priceStatus(file = `${PRICES}/status.json`): Promise<PriceStatus | undefined> {
  try {
    return JSON.parse(await readFile(file, "utf8")) as PriceStatus;
  } catch {
    return undefined;
  }
}

const HOUR = 3_600;
/** The newest finished hour starts at most 2 hours ago. After that comes the time that the price server needs. */
const OLD = 4 * HOUR;

export function priceText(status: PriceStatus | undefined, now = Date.now() / 1000): string {
  if (!status) return "⏳ Prices: the log starts";
  const problem = status.problem ? `. Problem: ${status.problem}` : "";
  if (status.newest_hour === null) return problem ? `❌ Prices: none yet${problem}` : "⏳ Prices: the log starts";
  const hours = status.hours.toLocaleString("en-US");
  // `newest_hour` is the start of that hour. The prices are complete at its end.
  const text = `Prices: ${hours} hours in the log, newest <t:${status.newest_hour + HOUR}:R>`;
  const missing = status.missing > 0 ? `. ${status.missing.toLocaleString("en-US")} ${status.missing === 1 ? "hour is" : "hours are"} not there yet` : "";
  return `${now - status.newest_hour > OLD ? "⚠️" : "✅"} ${text}${missing}${problem}`;
}
