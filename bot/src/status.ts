import type { LlmState } from "./llm.js";

const LLM_TEXT: Record<LlmState, string> = {
  ready: "✅ Language model: ready",
  loading: "⏳ Language model: loading. The first start downloads it and can take many minutes",
  offline: "❌ Language model: no answer. Check that the OSRS-LLM container runs",
};

export function statusText(llm: LlmState, version: string, startedAt: Date): string {
  return [
    "**OSRS Assistant**",
    "✅ Discord: connected",
    LLM_TEXT[llm],
    "🚧 Wiki, prices and account data: not built yet",
    `Version ${version}, started <t:${Math.floor(startedAt.getTime() / 1000)}:R>`,
  ].join("\n");
}
