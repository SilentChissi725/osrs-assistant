import assert from "node:assert/strict";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import OpusScript from "opusscript";
import { judge, type RunStats } from "./report.js";
import { SpeakerRecorder } from "./speaker.js";

const FRAME = 960; // 20 ms at 48 kHz

function tonePackets(count: number): Buffer[] {
  const encoder = new OpusScript(48_000, 2, OpusScript.Application.AUDIO);
  return Array.from({ length: count }, (_, n) => {
    const pcm = Buffer.alloc(FRAME * 4);
    for (let i = 0; i < FRAME; i++) {
      const v = Math.round(Math.sin((2 * Math.PI * 440 * (n * FRAME + i)) / 48_000) * 8000);
      pcm.writeInt16LE(v, i * 4);
      pcm.writeInt16LE(v, i * 4 + 2);
    }
    return Buffer.from(encoder.encode(pcm, FRAME));
  });
}

test("decodes speech to a correct wav file and survives bad packets", () => {
  const path = join(mkdtempSync(join(tmpdir(), "m0-")), "a.wav");
  const speaker = new SpeakerRecorder("A", path);
  const packets = tonePackets(100);
  packets.slice(0, 50).forEach((p) => speaker.push(p));
  speaker.push(Buffer.from([0xff, 0xff, 0xff, 0xff])); // not valid Opus
  packets.slice(50).forEach((p) => speaker.push(p));
  speaker.close();
  speaker.close(); // a second close must be safe

  assert.equal(speaker.packets, 101);
  assert.equal(speaker.decodeErrors, 1);
  assert.equal(speaker.seconds, 2);

  const wav = readFileSync(path);
  assert.equal(wav.readUInt32LE(24), 48_000);
  assert.equal(wav.readUInt32LE(40), wav.length - 44);
  assert.equal(wav.length - 44, 2 * 48_000 * 2);

  // Count zero crossings in the second half: a 440 Hz tone has 880 each second.
  let crossings = 0;
  const at = (i: number) => wav.readInt16LE(44 + i * 2);
  for (let i = 48_001; i < 96_000; i++) if (at(i - 1) < 0 !== at(i) < 0) crossings++;
  assert.ok(Math.abs(crossings - 880) < 20, `crossings: ${crossings}`);
});

const good: RunStats = {
  elapsedSeconds: 660,
  reconnects: 1,
  daveDecryptFailures: 3,
  speakers: ["A", "B"].map((name) => ({
    name, packets: 5000, decodeErrors: 1, streamRestarts: 0, seconds: 100, packetsAfterReconnect: 900,
  })),
};
const failed = (run: RunStats) => judge(run).filter((c) => !c.ok).map((c) => c.name);

test("passes a good run", () => assert.deepEqual(failed(good), []));
test("fails when no one spoke", () => assert.ok(failed({ ...good, speakers: [] }).length >= 3));
test("fails on many decryption failures", () =>
  assert.deepEqual(failed({ ...good, daveDecryptFailures: 500 }), ["Less than 1% bad packets"]));
test("fails when a speaker is silent after the reconnect", () => {
  const speakers = [good.speakers[0]!, { ...good.speakers[1]!, packetsAfterReconnect: 0 }];
  assert.deepEqual(failed({ ...good, speakers }), ["Bot hears all speakers after a reconnect"]);
});
