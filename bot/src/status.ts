import type { LlmState } from "./llm.js";
import { priceText, type PriceStatus } from "./prices.js";
import { wikiText, type WikiStatus } from "./wiki.js";

const LLM_TEXT: Record<LlmState, string> = {
  ready: "✅ Language model: ready",
  loading: "⏳ Language model: loading. The first start downloads it and can take many minutes",
  offline: "❌ Language model: no answer. Look at the container log, lines that start with [model]",
};

export function statusText(llm: LlmState, prices: PriceStatus | undefined, account: string, wiki: WikiStatus | undefined, version: string, startedAt: Date): string {
  return [
    "**OSRS Assistant**",
    "✅ Discord: connected",
    LLM_TEXT[llm],
    priceText(prices),
    account,
    wikiText(wiki),
    `Version ${version}, started <t:${Math.floor(startedAt.getTime() / 1000)}:R>`,
  ].join("\n");
}
