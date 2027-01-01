import { Client, DiscordjsError, DiscordjsErrorCodes, Events, GatewayIntentBits } from "discord.js";
import { COMMANDS, runCommand, suggestNames } from "./commands.js";
import { readConfig } from "./config.js";
import { beat, HEARTBEAT_MS } from "./heartbeat.js";
import { llmState, type LlmState } from "./llm.js";
import { answerProblem } from "./problems.js";
import { voicePresence } from "./presence.js";
import { FATAL_EXIT } from "./supervisor.js";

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

client.once(Events.ClientReady, async (ready) => {
  try {
    const guild = await ready.guilds.fetch(config.guildId);
    // This also removes commands of earlier versions.
    await guild.commands.set(COMMANDS);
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
  if (!interaction.isChatInputCommand() && !interaction.isAutocomplete()) return;
  try {
    if (interaction.isAutocomplete()) await suggestNames(interaction);
    else await runCommand(interaction, config, startedAt);
  } catch (error) {
    console.error(answerProblem(interaction.commandName, error));
  }
});
client.on(Events.VoiceStateUpdate, (before, after) => voicePresence.update(after.id, before.channelId, after.channelId));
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
