import { entersState, VoiceConnectionStatus, type VoiceConnection } from "@discordjs/voice";

export interface ReconnectOptions {
  pauseMs?: number;
  timeoutMs?: number;
}

/** Leaves the voice channel, joins it again and waits until the bot can hear. */
export async function leaveAndRejoin(
  connection: VoiceConnection,
  channelId: string,
  { pauseMs = 2_000, timeoutMs = 30_000 }: ReconnectOptions = {},
): Promise<void> {
  connection.disconnect();
  await new Promise((resolve) => setTimeout(resolve, pauseMs));
  // disconnect() erases the channel ID in the library. Without it, rejoin() asks for "no channel" and waits forever.
  connection.rejoin({ channelId, selfDeaf: false, selfMute: false });
  try {
    await entersState(connection, VoiceConnectionStatus.Ready, timeoutMs);
  } catch {
    throw new Error(
      `The bot could not join again in ${timeoutMs / 1000} seconds (state: ${connection.state.status}).`,
    );
  }
}
