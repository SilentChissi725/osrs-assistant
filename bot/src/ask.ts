/** Questions to the assistant (api/assistant), which runs in the same container. */
const ASSISTANT_URL = "http://127.0.0.1:8091";
const MAX_MESSAGE = 2_000;

export interface Reply {
  answer?: string;
  sources?: { title: string; link: string }[];
  seconds?: number;
  error?: string;
}

export interface Progress {
  step?: string;
  /** The answer so far, while the model writes it. */
  text?: string;
}

/** The assistant sends one line of JSON for each step. The last line has the answer or a problem. */
export async function askAssistant(
  discord: string, question: string, onProgress: (progress: Progress) => Promise<void>, voiceSince?: number, url = ASSISTANT_URL,
): Promise<Reply> {
  try {
    const response = await fetch(`${url}/ask`, {
      method: "POST",
      body: JSON.stringify({ discord, question, voice_since: voiceSince }),
      headers: { "Content-Type": "application/json" },
      signal: AbortSignal.timeout(600_000), // other questions can be first
    });
    if (!response.ok || !response.body) return { error: "The assistant has a problem. Try again." };
    let rest = "";
    const decoder = new TextDecoder();
    let last: Reply = {};
    for await (const bytes of response.body) {
      rest += decoder.decode(bytes, { stream: true });
      const lines = rest.split("\n");
      rest = lines.pop() ?? "";
      for (const line of lines) {
        const event = JSON.parse(line) as Reply & Progress;
        if (event.step || event.text) await onProgress(event);
        else last = event;
      }
    }
    return last.answer || last.error ? last : { error: "The assistant stopped before it had an answer. Try again." };
  } catch {
    return { error: "The assistant does not answer now. `/status` shows what works." };
  }
}

export async function forget(discord: string, url = ASSISTANT_URL): Promise<void> {
  await fetch(`${url}/forget`, {
    method: "POST",
    body: JSON.stringify({ discord }),
    headers: { "Content-Type": "application/json" },
    signal: AbortSignal.timeout(5_000),
  }).catch(() => undefined);
}

/** What the player sees while the assistant works. */
export function progressText(question: string, { step, text }: Progress): string {
  if (!text) return `🔎 ${step}…`;
  const start = `> ${question.replace(/\s+/g, " ").slice(0, 300)}\n`;
  return `${start}${text.slice(0, MAX_MESSAGE - start.length - 3)} ✍️`;
}

/** The messages for Discord. A long answer becomes more than one message, divided between lines. */
export function answerText(question: string, { answer, sources = [], seconds, error }: Reply): string[] {
  const asked = `> ${question.replace(/\s+/g, " ").slice(0, 300)}`;
  if (!answer) return [`${asked}\n⚠️ ${error ?? "No answer."}`];
  const read = sources.map(({ title, link }) => `[${title}](<${link}>)`).join(", ");
  const end = `-# ${read ? `Wiki: ${read} (CC BY-NC-SA 3.0). ` : ""}${seconds === undefined ? "" : `${Math.round(seconds)} s. `}I can be wrong.`;
  const messages = [""];
  for (const line of [asked, ...answer.split("\n"), end]) {
    for (let start = 0; start === 0 || start < line.length; start += MAX_MESSAGE - 1) {
      const piece = line.slice(start, start + MAX_MESSAGE - 1);
      const now = messages.at(-1) as string;
      if (now.length + piece.length + 1 > MAX_MESSAGE) messages.push(piece);
      else messages[messages.length - 1] = now ? `${now}\n${piece}` : piece;
    }
  }
  return messages;
}
