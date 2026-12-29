import assert from "node:assert/strict";
import { test } from "node:test";
import { joinVoiceChannel, type DiscordGatewayAdapterCreator } from "@discordjs/voice";
import { leaveAndRejoin } from "./reconnect.js";

interface JoinRequest {
  op: number;
  d: { channel_id: string | null; self_deaf: boolean };
}

test("asks Discord for the same channel after it leaves", async () => {
  const sent: JoinRequest[] = [];
  // Stands in for Discord: it stores each request and never answers.
  const adapterCreator: DiscordGatewayAdapterCreator = () => ({
    sendPayload: (payload) => {
      sent.push(structuredClone(payload) as JoinRequest);
      return true;
    },
    destroy: () => undefined,
  });
  const connection = joinVoiceChannel({ guildId: "1", channelId: "42", selfDeaf: false, adapterCreator });
  // The library refuses to leave while it still connects, so put it in a connected-like state.
  connection.state = { status: "disconnected", reason: 0, adapter: (connection.state as any).adapter } as any;

  await assert.rejects(leaveAndRejoin(connection, "42", { pauseMs: 1, timeoutMs: 20 }), /could not join again/);
  assert.deepEqual(sent.map((p) => p.d.channel_id), ["42", null, "42"]);
  assert.equal(sent.at(-1)?.d.self_deaf, false);
  connection.destroy();
});
