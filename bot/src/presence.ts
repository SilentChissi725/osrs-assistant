/** Since when a player is in a voice channel. The assistant keeps the conversation as long as he stays there. */
export class VoicePresence {
  private readonly joined = new Map<string, number>();

  constructor(private readonly startedAt = Date.now()) {}

  update(user: string, before: string | null, after: string | null, now = Date.now()): void {
    if (!after) this.joined.delete(user);
    else if (!before) this.joined.set(user, now); // A change of the channel is the same visit.
  }

  /** In seconds. A player who was there before the bot started counts from the start of the bot. */
  since(user: string, inVoice: boolean): number | undefined {
    return inVoice ? (this.joined.get(user) ?? this.startedAt) / 1000 : undefined;
  }
}

export const voicePresence = new VoicePresence();
