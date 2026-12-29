/**
 * M0 voice test. It proves that a bot can hear people in an encrypted Discord voice channel.
 * It records speech to .wav files on the server. Delete the files after the test.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { Readable } from "node:stream";
import {
  createAudioPlayer,
  createAudioResource,
  EndBehaviorType,
  entersState,
  joinVoiceChannel,
  StreamType,
  VoiceConnectionStatus,
  type VoiceConnection,
} from "@discordjs/voice";
import {
  ApplicationCommandOptionType,
  Client,
  Events,
  GatewayIntentBits,
  MessageFlags,
  type ChatInputCommandInteraction,
  type VoiceBasedChannel,
} from "discord.js";
import { formatReport, type RunStats } from "./report.js";
import { SAMPLE_RATE, SpeakerRecorder } from "./speaker.js";

const COMMAND = "osrs-voicetest";

function env(name: string): string {
  const value = process.env[name];
  if (!value) {
    console.error(`Set ${name} in .env`);
    process.exit(1);
  }
  return value;
}

const token = env("DISCORD_TOKEN");
const guildId = env("DISCORD_GUILD_ID");
const ownerId = env("OWNER_ID");
const outDir = process.env.OUT_DIR ?? "./out";

function chime(): Readable {
  const frames = SAMPLE_RATE * 0.4;
  const pcm = Buffer.alloc(frames * 4);
  for (let i = 0; i < frames; i++) {
    const fade = Math.min(1, i / 500, (frames - i) / 500);
    const v = Math.round(Math.sin((2 * Math.PI * 660 * i) / SAMPLE_RATE) * 6000 * fade);
    pcm.writeInt16LE(v, i * 4);
    pcm.writeInt16LE(v, i * 4 + 2);
  }
  return Readable.from([pcm]);
}

class VoiceTest {
  private readonly speakers = new Map<string, SpeakerRecorder>();
  private readonly started = Date.now();
  private readonly dir: string;
  private daveDecryptFailures = 0;
  private reconnects = 0;
  private stopped = false;
  private readonly timer: NodeJS.Timeout;

  private constructor(
    private readonly channel: VoiceBasedChannel,
    private readonly connection: VoiceConnection,
    minutes: number,
    private readonly onEnd: (report: string) => void,
  ) {
    this.dir = join(outDir, new Date().toISOString().replace(/[:.]/g, "-"));
    mkdirSync(this.dir, { recursive: true });

    // Never print debug messages: they can contain voice session keys.
    connection.on("debug", (m) => {
      if (m.includes("Failed to decrypt a packet")) this.daveDecryptFailures++;
    });
    connection.on("error", (e) => console.error("Voice connection error:", e.message));
    connection.on("stateChange", (a, b) => {
      if (a.status !== b.status) console.log(`Voice: ${a.status} -> ${b.status}`);
    });
    connection.receiver.speaking.on("start", (userId) => this.listen(userId));
    this.timer = setTimeout(() => this.stop(), minutes * 60_000);
  }

  static async start(channel: VoiceBasedChannel, minutes: number, onEnd: (report: string) => void) {
    const connection = joinVoiceChannel({
      channelId: channel.id,
      guildId: channel.guild.id,
      adapterCreator: channel.guild.voiceAdapterCreator,
      selfDeaf: false,
      selfMute: false,
      debug: true,
    });
    try {
      await entersState(connection, VoiceConnectionStatus.Ready, 30_000);
    } catch {
      connection.destroy();
      throw new Error("The bot could not join the voice channel in 30 seconds.");
    }
    const test = new VoiceTest(channel, connection, minutes, onEnd);
    const player = createAudioPlayer();
    player.on("error", (e) => console.error("Playback error:", e.message));
    connection.subscribe(player);
    player.play(createAudioResource(chime(), { inputType: StreamType.Raw }));
    return test;
  }

  private listen(userId: string): void {
    const { receiver } = this.connection;
    if (this.stopped || receiver.subscriptions.has(userId)) return;

    // Subscribe before any "await", or the first words are lost.
    const stream = receiver.subscribe(userId, { end: { behavior: EndBehaviorType.Manual } });
    let speaker = this.speakers.get(userId);
    if (speaker) {
      speaker.streamRestarts++;
    } else {
      const member = this.channel.guild.members.cache.get(userId);
      if (member?.user.bot) {
        stream.destroy();
        return;
      }
      speaker = new SpeakerRecorder(member?.displayName ?? userId, join(this.dir, `${userId}.wav`));
      this.speakers.set(userId, speaker);
      console.log(`Hearing ${speaker.name}`);
    }
    const current = speaker;
    stream.on("data", (packet: Buffer) => current.push(packet));
    // The library closes the stream after repeated decryption failures.
    // The next "start" event then calls listen() again and makes a new one.
    stream.on("error", (e) => console.error(`Stream error for ${current.name}: ${e.message}`));
  }

  async reconnect(): Promise<void> {
    this.connection.disconnect();
    await new Promise((resolve) => setTimeout(resolve, 2_000));
    this.connection.rejoin();
    await entersState(this.connection, VoiceConnectionStatus.Ready, 30_000);
    this.reconnects++;
    for (const speaker of this.speakers.values()) speaker.markReconnect();
  }

  stop(): void {
    if (this.stopped) return;
    this.stopped = true;
    clearTimeout(this.timer);
    this.connection.destroy();
    for (const speaker of this.speakers.values()) speaker.close();
    const run: RunStats = {
      elapsedSeconds: (Date.now() - this.started) / 1000,
      reconnects: this.reconnects,
      daveDecryptFailures: this.daveDecryptFailures,
      speakers: [...this.speakers.values()].map((s) => ({
        name: s.name,
        packets: s.packets,
        decodeErrors: s.decodeErrors,
        streamRestarts: s.streamRestarts,
        seconds: s.seconds,
        packetsAfterReconnect: s.packetsAfterReconnect,
      })),
    };
    const report = formatReport(run);
    writeFileSync(join(this.dir, "report.json"), JSON.stringify(run, null, 2));
    writeFileSync(join(this.dir, "report.txt"), report);
    console.log(report);
    this.onEnd(report);
  }
}

let active: VoiceTest | undefined;

async function handle(interaction: ChatInputCommandInteraction): Promise<void> {
  const reply = (content: string) => interaction.editReply({ content });
  await interaction.deferReply({ flags: MessageFlags.Ephemeral });
  if (interaction.user.id !== ownerId) return void (await reply("Only the owner can run this test."));

  switch (interaction.options.getSubcommand()) {
    case "start": {
      if (active) return void (await reply("A test is running already."));
      const member = await interaction.guild?.members.fetch(interaction.user.id);
      const channel = member?.voice.channel;
      if (!channel) return void (await reply("Join a voice channel first."));
      const minutes = interaction.options.getInteger("minutes") ?? 11;
      await channel.send(
        `🔴 **Voice test: this channel is being recorded for ${minutes} minutes.** ` +
          "Files stay on the owner's server. Leave the channel if you do not want this.",
      );
      active = await VoiceTest.start(channel, minutes, (report) => {
        active = undefined;
        channel.send(report).catch((e: Error) => console.error("Could not send the report:", e.message));
      });
      return void (await reply("Test started. You should hear a short sound. Use `reconnect` one time in the middle."));
    }
    case "reconnect":
      if (!active) return void (await reply("No test is running."));
      await active.reconnect();
      return void (await reply("Reconnected. All speakers must talk again now."));
    case "stop":
      if (!active) return void (await reply("No test is running."));
      active.stop();
      return void (await reply("Test stopped."));
  }
}

const client = new Client({ intents: [GatewayIntentBits.Guilds, GatewayIntentBits.GuildVoiceStates] });

client.once(Events.ClientReady, async (ready) => {
  const guild = await ready.guilds.fetch(guildId);
  // "create" adds or updates this one command. Other commands of the bot stay.
  await guild.commands.create({
    name: COMMAND,
    description: "Milestone 0 voice receive test (owner only)",
    options: [
      {
        name: "start",
        description: "Record this voice channel",
        type: ApplicationCommandOptionType.Subcommand,
        options: [
          {
            name: "minutes",
            description: "Default 11",
            type: ApplicationCommandOptionType.Integer,
            min_value: 1,
            max_value: 30,
          },
        ],
      },
      { name: "reconnect", description: "Leave and join again", type: ApplicationCommandOptionType.Subcommand },
      { name: "stop", description: "Stop and show the result", type: ApplicationCommandOptionType.Subcommand },
    ],
  });
  console.log(`Ready as ${ready.user.tag}. Use /${COMMAND} start in ${guild.name}.`);
});

client.on(Events.InteractionCreate, (interaction) => {
  if (!interaction.isChatInputCommand() || interaction.commandName !== COMMAND) return;
  handle(interaction).catch(async (e: Error) => {
    console.error(e.message);
    await interaction.editReply({ content: `Error: ${e.message}` }).catch(() => undefined);
  });
});

for (const signal of ["SIGINT", "SIGTERM"] as const) {
  process.on(signal, () => {
    active?.stop();
    void client.destroy().finally(() => process.exit(0));
  });
}

client.login(token).catch((e: Error) => {
  console.error("Discord login failed:", e.message);
  process.exit(1);
});
