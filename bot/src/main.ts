import { Client, DiscordjsError, DiscordjsErrorCodes, Events, GatewayIntentBits, MessageFlags, type Guild } from "discord.js";
import { readConfig } from "./config.js";
import { beat, HEARTBEAT_MS } from "./heartbeat.js";
import { llmState, type LlmState } from "./llm.js";
import { priceStatus } from "./prices.js";
import { answerProblem } from "./problems.js";
import { statusText } from "./status.js";
import { FATAL_EXIT } from "./supervisor.js";

/** Commands of earlier versions of this bot that must not show in Discord any more. */
const OLD_COMMANDS = ["osrs-voicetest"];

const result = readConfig(process.env);
if ("problems" in result) {
  for (const problem of result.problems) console.error(problem);
  process.exit(FATAL_EXIT);
}
const { config } = result;
const startedAt = new Date();

const client = new Client({ intents: [GatewayIntentBits.Guilds, GatewayIntentBits.GuildVoiceStates] });

let lastLlmState: LlmState | undefined;
async function logLlmChange(): Promise<void> {
  const state = await llmState(config.llmUrl);
  if (state !== lastLlmState) console.log(`Language model: ${state}`);
  lastLlmState = state;
}

async function registerCommands(guild: Guild): Promise<void> {
  await guild.commands.create({ name: "status", description: "Show if the OSRS Assistant works" });
  const existing = await guild.commands.fetch();
  for (const command of existing.values()) {
    if (OLD_COMMANDS.includes(command.name)) await command.delete();
  }
}

client.once(Events.ClientReady, async (ready) => {
  try {
    const guild = await ready.guilds.fetch(config.guildId);
    await registerCommands(guild);
    console.log(`Ready as ${ready.user.tag} in ${guild.name}. Version ${config.version}.`);
  } catch (error) {
    console.error(`Could not set up the commands: ${(error as Error).message}`);
    console.error("Check DISCORD_GUILD_ID, and that the bot is a member of that server.");
    await client.destroy();
    process.exit(1);
  }
  beat();
  await logLlmChange();
  setInterval(() => {
    if (client.isReady()) beat();
    void logLlmChange();
  }, HEARTBEAT_MS);
});

client.on(Events.InteractionCreate, async (interaction) => {
  if (!interaction.isChatInputCommand() || interaction.commandName !== "status") return;
  try {
    await interaction.deferReply({ flags: MessageFlags.Ephemeral });
    await interaction.editReply(statusText(await llmState(config.llmUrl), await priceStatus(), config.version, startedAt));
  } catch (error) {
    console.error(answerProblem("status", error));
  }
});
client.on(Events.Error, (error) => console.error(`Discord error: ${error.message}`));

for (const signal of ["SIGINT", "SIGTERM"] as const) {
  process.on(signal, () => void client.destroy().finally(() => process.exit(0)));
}

client.login(config.token).catch((error: Error) => {
  console.error(`Discord login failed: ${error.message}`);
  // A wrong token stays wrong. Other problems, such as no internet, can go away.
  const wrongToken = error instanceof DiscordjsError && error.code === DiscordjsErrorCodes.TokenInvalid;
  process.exit(wrongToken ? FATAL_EXIT : 1);
});
