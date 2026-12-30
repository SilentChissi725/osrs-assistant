import { spawn, type ChildProcess } from "node:child_process";
import { createInterface } from "node:readline";

/** A program ends with this code if only the owner can correct the problem. It is not started again. */
export const FATAL_EXIT = 78;

export interface Service {
  name: string;
  command: string;
  args: string[];
  env: NodeJS.ProcessEnv;
  cwd?: string;
  uid?: number;
  gid?: number;
}

export interface Timing {
  firstDelayMs: number;
  maxDelayMs: number;
  /** After this time without a stop, the delay starts again at the first value. */
  stableMs: number;
  killMs: number;
}

const DEFAULT_TIMING: Timing = { firstDelayMs: 1_000, maxDelayMs: 60_000, stableMs: 60_000, killMs: 8_000 };

/** Runs several programs in one container. If one stops, it starts that one again and leaves the others alone. */
export class Supervisor {
  private readonly children = new Map<string, ChildProcess>();
  private readonly timers = new Set<NodeJS.Timeout>();
  private stopping = false;
  private readonly timing: Timing;

  constructor(private readonly log: (line: string) => void, timing: Partial<Timing> = {}) {
    this.timing = { ...DEFAULT_TIMING, ...timing };
  }

  start(service: Service, delay = this.timing.firstDelayMs): void {
    const startedAt = Date.now();
    const child = spawn(service.command, service.args, {
      env: service.env,
      cwd: service.cwd,
      uid: service.uid,
      gid: service.gid,
      stdio: ["ignore", "pipe", "pipe"],
    });
    this.children.set(service.name, child);
    for (const stream of [child.stdout, child.stderr]) {
      createInterface({ input: stream }).on("line", (line) => this.log(`[${service.name}] ${line}`));
    }

    let ended = false;
    const end = (reason: string, code: number | null) => {
      if (ended) return;
      ended = true;
      this.children.delete(service.name);
      if (this.stopping) return;
      if (code === FATAL_EXIT) {
        this.log(`[${service.name}] stopped. Correct the problem, then restart the container.`);
        return;
      }
      const wait = Date.now() - startedAt >= this.timing.stableMs ? this.timing.firstDelayMs : delay;
      this.log(`[${service.name}] stopped (${reason}). It starts again in ${Math.ceil(wait / 1000)} s.`);
      const timer = setTimeout(() => {
        this.timers.delete(timer);
        this.start(service, Math.min(wait * 2, this.timing.maxDelayMs));
      }, wait);
      this.timers.add(timer);
    };
    child.on("error", (error) => end(error.message, null));
    child.on("exit", (code, signal) => end(signal ? `signal ${signal}` : `code ${code}`, code));
  }

  async stop(): Promise<void> {
    this.stopping = true;
    for (const timer of this.timers) clearTimeout(timer);
    await Promise.all(
      [...this.children.values()].map(
        (child) =>
          new Promise<void>((resolve) => {
            const kill = setTimeout(() => child.kill("SIGKILL"), this.timing.killMs);
            child.once("exit", () => {
              clearTimeout(kill);
              resolve();
            });
            child.kill("SIGTERM");
          }),
      ),
    );
  }
}
