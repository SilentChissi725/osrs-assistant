import {
  ApplicationCommandOptionType as Option,
  MessageFlags,
  type ApplicationCommandDataResolvable,
  type AutocompleteInteraction,
  type ChatInputCommandInteraction,
} from "discord.js";
import { AccountProblem, accounts, accountText, kills, killsText, listText, register, registerText, searchWiki, unlink, use } from "./accounts.js";
import { answerText, askAssistant, forget, progressText } from "./ask.js";
import type { Config } from "./config.js";
import { llmState } from "./llm.js";
import { voicePresence } from "./presence.js";
import { priceStatus } from "./prices.js";
import { statusText } from "./status.js";
import { askForUpdate, foundText, wikiStatus, wikiText } from "./wiki.js";

const rsn = (description: string, required: boolean) =>
  ({ name: "name", description, type: Option.String, required, autocomplete: true, maxLength: 12 }) as const;

export const COMMANDS: ApplicationCommandDataResolvable[] = [
  {
    name: "ask",
    description: "Ask the Wise Old Man about OSRS. He remembers your last questions. Only you see it",
    options: [{ name: "question", description: "Write it as you like, typing errors are fine", type: Option.String, required: true, maxLength: 1000 }],
  },
  { name: "forget", description: "Start a new conversation: the Wise Old Man forgets your last questions" },
  { name: "status", description: "Show if the OSRS Assistant works" },
  { name: "register", description: "Link your RuneScape account, so that answers can use your levels, quests and bank" },
  {
    name: "wiki",
    description: "The offline copy of the OSRS Wiki",
    options: [
      {
        name: "search",
        description: "Find the wiki pages for a question. This is only the search, not an answer",
        type: Option.Subcommand,
        options: [{ name: "question", description: "For example: best setup for vorkath", type: Option.String, required: true, maxLength: 200 }],
      },
      { name: "status", description: "Show the age of the wiki copy", type: Option.Subcommand },
      { name: "update", description: "Look for changed pages now. Only for the owner of the bot", type: Option.Subcommand },
    ],
  },
  {
    name: "account",
    description: "Your linked RuneScape accounts",
    options: [
      { name: "list", description: "Show your linked accounts", type: Option.Subcommand },
      {
        name: "kills",
        description: "Your boss kills and raids. Sends your player name to the official hiscores",
        type: Option.Subcommand,
        options: [rsn("Player name. Empty: the account for your answers", false)],
      },
      {
        name: "use",
        description: "Select the account for answers",
        type: Option.Subcommand,
        options: [rsn("Player name. Empty: always the account that you played last", false)],
      },
      {
        name: "unlink",
        description: "Remove an account and delete all its data here",
        type: Option.Subcommand,
        options: [rsn("Player name", true)],
      },
    ],
  },
];

async function answer(interaction: ChatInputCommandInteraction, config: Config, startedAt: Date): Promise<string> {
  const user = interaction.user.id;
  if (interaction.commandName === "status") {
    const [llm, prices, list, wiki] = await Promise.all([
      llmState(config.llmUrl), priceStatus(), accounts(user).catch(() => undefined), wikiStatus(),
    ]);
    return statusText(llm, prices, accountText(list), wiki, config.version, startedAt);
  }
  if (interaction.commandName === "forget") {
    await forget(user);
    return "I forgot our conversation. Ask me something new.";
  }
  if (interaction.commandName === "register") return registerText(await register(user));
  if (interaction.commandName === "wiki") {
    if (interaction.options.getSubcommand() === "status") return wikiText(await wikiStatus());
    if (interaction.options.getSubcommand() === "search") {
      const question = interaction.options.getString("question", true);
      return foundText(question, await searchWiki(question));
    }
    if (!config.ownerId || user !== config.ownerId) return "⚠️ Only the owner of the bot can start an update.";
    await askForUpdate();
    return "I look for changed pages in the next minute. `/wiki status` shows the progress.";
  }
  const name = interaction.options.getString("name");
  switch (interaction.options.getSubcommand()) {
    case "kills":
      return killsText(await kills(user, name));
    case "use":
      await use(user, name);
      return name ? `I use **${name}** for your answers.` : "I use the account that you played last.";
    case "unlink":
      await unlink(user, name ?? "");
      return `**${name}** is unlinked, and its data is deleted.`;
    default:
      return listText(await accounts(user));
  }
}

/** The answer can take some seconds, so the player sees what happens until then. */
async function runAsk(interaction: ChatInputCommandInteraction): Promise<void> {
  const question = interaction.options.getString("question", true);
  const member = interaction.inCachedGuild() ? interaction.member : undefined;
  const voiceSince = voicePresence.since(interaction.user.id, Boolean(member?.voice.channelId));
  let shown = 0;
  const reply = await askAssistant(interaction.user.id, question, async (progress) => {
    if (Date.now() - shown < 1_200) return; // Discord limits the number of changes.
    shown = Date.now();
    await interaction.editReply({ content: progressText(question, progress), allowedMentions: { parse: [] } }).catch(() => undefined);
  }, voiceSince);
  const [first = "", ...rest] = answerText(question, reply);
  await interaction.editReply({ content: first, allowedMentions: { parse: [] } });
  for (const content of rest) await interaction.followUp({ content, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
}

/** Each reply is hidden: only the player who asks can see it. */
export async function runCommand(interaction: ChatInputCommandInteraction, config: Config, startedAt: Date): Promise<void> {
  await interaction.deferReply({ flags: MessageFlags.Ephemeral });
  if (interaction.commandName === "ask") return runAsk(interaction);
  let text: string;
  try {
    text = await answer(interaction, config, startedAt);
  } catch (error) {
    if (!(error instanceof AccountProblem)) throw error;
    text = `⚠️ ${error.message}`;
  }
  // A player name must not be able to mention people.
  await interaction.editReply({ content: text, allowedMentions: { parse: [] } });
}

export async function suggestNames(interaction: AutocompleteInteraction): Promise<void> {
  const start = interaction.options.getFocused().toLowerCase();
  const list = await accounts(interaction.user.id).catch(() => []);
  const names = list.map((account) => account.rsn).filter((name) => name.toLowerCase().startsWith(start));
  await interaction.respond(names.slice(0, 25).map((name) => ({ name, value: name })));
}
