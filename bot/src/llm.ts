export type LlmState = "ready" | "loading" | "offline";

/** llama.cpp answers 503 while it downloads or loads the model. */
export async function llmState(baseUrl: string, timeoutMs = 2_000): Promise<LlmState> {
  try {
    const response = await fetch(`${baseUrl}/health`, { signal: AbortSignal.timeout(timeoutMs) });
    await response.body?.cancel();
    if (response.ok) return "ready";
    return response.status === 503 ? "loading" : "offline";
  } catch {
    return "offline";
  }
}
