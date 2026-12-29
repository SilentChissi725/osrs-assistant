import { closeSync, openSync, writeSync } from "node:fs";

/** Writes 16-bit PCM to disk as it arrives, so a long recording does not fill memory. */
export class WavWriter {
  private readonly fd: number;
  private bytes = 0;
  private closed = false;

  constructor(path: string, private readonly sampleRate: number, private readonly channels: number) {
    this.fd = openSync(path, "w");
    writeSync(this.fd, this.header());
  }

  write(pcm: Buffer): void {
    if (this.closed) return;
    writeSync(this.fd, pcm, 0, pcm.length, 44 + this.bytes);
    this.bytes += pcm.length;
  }

  close(): void {
    if (this.closed) return;
    this.closed = true;
    writeSync(this.fd, this.header(), 0, 44, 0); // the size is known only now
    closeSync(this.fd);
  }

  private header(): Buffer {
    const h = Buffer.alloc(44);
    const blockAlign = this.channels * 2;
    h.write("RIFF", 0);
    h.writeUInt32LE(36 + this.bytes, 4);
    h.write("WAVEfmt ", 8);
    h.writeUInt32LE(16, 16);
    h.writeUInt16LE(1, 20);
    h.writeUInt16LE(this.channels, 22);
    h.writeUInt32LE(this.sampleRate, 24);
    h.writeUInt32LE(this.sampleRate * blockAlign, 28);
    h.writeUInt16LE(blockAlign, 32);
    h.writeUInt16LE(16, 34);
    h.write("data", 36);
    h.writeUInt32LE(this.bytes, 40);
    return h;
  }
}
