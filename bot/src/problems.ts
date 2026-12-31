/** Discord: "Unknown interaction" and "Interaction has already been acknowledged". */
const ANSWERED_OR_LATE = [10062, 40060];

/** Text for the log if the bot cannot answer a command. */
export function answerProblem(command: string, error: unknown): string {
  const { code, message } = error as { code?: unknown; message?: string };
  const text = `/${command} failed: ${message ?? String(error)}`;
  if (!ANSWERED_OR_LATE.includes(code as number)) return text;
  return `${text}. If Discord showed a different answer, a second program uses the same bot token. ` +
    "Reset the token in the Discord Developer Portal and put the new one in this container. If not, the answer was too late: try again.";
}
