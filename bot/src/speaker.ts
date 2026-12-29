import OpusScript from "opusscript";
import { WavWriter } from "./wav.js";

export const SAMPLE_RATE = 48_000;
const CHANNELS = 2;

/** Decodes the audio of one speaker and counts what went wrong. */
export class SpeakerRecorder {
  packets = 0;
  decodeErrors = 0;
  streamRestarts = 0;
  samples = 0;
  packetsAfterReconnect = 0;
  private reconnected = false;
  private closed = false;
  private readonly decoder = new OpusScript(SAMPLE_RATE, CHANNELS, OpusScript.Application.VOIP);
  private readonly wav: WavWriter;

  constructor(readonly name: string, path: string) {
    this.wav = new WavWriter(path, SAMPLE_RATE, 1);
  }

  push(opus: Buffer): void {
    if (this.closed) return;
    this.packets++;
    let stereo: Buffer;
    try {
      stereo = this.decoder.decode(opus);
    } catch {
      this.decodeErrors++;
      return;
    }
    if (this.reconnected) this.packetsAfterReconnect++;
    const frames = Math.floor(stereo.length / 4);
    const mono = Buffer.allocUnsafe(frames * 2);
    for (let i = 0; i < frames; i++) {
      mono.writeInt16LE((stereo.readInt16LE(i * 4) + stereo.readInt16LE(i * 4 + 2)) >> 1, i * 2);
    }
    this.samples += frames;
    this.wav.write(mono);
  }

  markReconnect(): void {
    this.reconnected = true;
    this.packetsAfterReconnect = 0;
  }

  get seconds(): number {
    return this.samples / SAMPLE_RATE;
  }

  close(): void {
    if (this.closed) return;
    this.closed = true;
    this.wav.close();
    this.decoder.delete();
  }
}
