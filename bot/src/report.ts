export interface SpeakerStats {
  name: string;
  packets: number;
  decodeErrors: number;
  streamRestarts: number;
  seconds: number;
  packetsAfterReconnect: number;
}

export interface RunStats {
  elapsedSeconds: number;
  reconnects: number;
  daveDecryptFailures: number;
  speakers: SpeakerStats[];
}

export interface Check {
  name: string;
  ok: boolean;
  detail: string;
}

export const MIN_SECONDS = 600;
const MIN_SPEECH_SECONDS = 20;
const MAX_LOSS = 0.01;

/** The M0 "done when" rules from PLAN.md. A person must also listen to the files. */
export function judge(run: RunStats): Check[] {
  const talkers = run.speakers.filter((s) => s.seconds >= MIN_SPEECH_SECONDS);
  const packets = run.speakers.reduce((n, s) => n + s.packets, 0);
  // A packet that fails decryption never reaches the decoder, so add both groups.
  const bad = run.daveDecryptFailures + run.speakers.reduce((n, s) => n + s.decodeErrors, 0);
  const loss = packets + run.daveDecryptFailures === 0 ? 1 : bad / (packets + run.daveDecryptFailures);
  const deaf = talkers.filter((s) => s.packetsAfterReconnect === 0).map((s) => s.name);
  return [
    {
      name: "Test time is 10 minutes or more",
      ok: run.elapsedSeconds >= MIN_SECONDS - 1,
      detail: `${(run.elapsedSeconds / 60).toFixed(1)} min`,
    },
    {
      name: `2 speakers with ${MIN_SPEECH_SECONDS} s of speech each`,
      ok: talkers.length >= 2,
      detail: `${talkers.length} speaker(s)`,
    },
    { name: "Less than 1% bad packets", ok: loss < MAX_LOSS, detail: `${(loss * 100).toFixed(2)}%` },
    {
      name: "Bot hears all speakers after a reconnect",
      ok: run.reconnects > 0 && talkers.length > 0 && deaf.length === 0,
      detail: run.reconnects === 0 ? "no reconnect was done" : deaf.length ? `silent: ${deaf.join(", ")}` : "yes",
    },
  ];
}

export function formatReport(run: RunStats): string {
  const checks = judge(run);
  return [
    `**Voice test: ${checks.every((c) => c.ok) ? "PASS" : "FAIL"}**`,
    ...checks.map((c) => `${c.ok ? "✅" : "❌"} ${c.name} (${c.detail})`),
    "",
    ...run.speakers.map(
      (s) =>
        `${s.name}: ${s.seconds.toFixed(0)} s speech, ${s.packets} packets, ` +
        `${s.decodeErrors} decode errors, ${s.streamRestarts} stream restarts`,
    ),
    `Decryption failures: ${run.daveDecryptFailures}. Reconnects: ${run.reconnects}.`,
    "Now listen to the .wav files. They must be clear, with no static.",
  ].join("\n");
}
