import { statSync, writeFileSync } from "node:fs";

export const HEARTBEAT_FILE = "/tmp/osrs-assistant-alive";
export const HEARTBEAT_MS = 30_000;

export function beat(file = HEARTBEAT_FILE): void {
  writeFileSync(file, "");
}

/** True if the bot was connected to Discord in the last 2 minutes. */
export function isAlive(file = HEARTBEAT_FILE, now = Date.now()): boolean {
  try {
    return now - statSync(file).mtimeMs < 120_000;
  } catch {
    return false;
  }
}
