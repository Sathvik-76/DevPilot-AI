import type { Usage } from "./api";

/** Dollars. A run costs a few cents at most, so small amounts keep four digits. */
export function dollars({ cost, cost_known }: Pick<Usage, "cost" | "cost_known">): string {
  if (!cost_known && cost === 0) return "no price";
  const amount = cost > 0 && cost < 0.0001 ? "<$0.0001" : `$${cost.toFixed(cost < 0.1 ? 4 : 2)}`;
  return cost_known ? amount : `over ${amount}`;
}

export function duration(seconds: number): string {
  if (seconds < 10) return `${seconds.toFixed(1)} s`;
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return seconds < 600 ? `${Math.floor(seconds / 60)} min ${Math.floor(seconds % 60)} s` : `${minutes} min`;
  return seconds < 172_800 ? `${Math.round(seconds / 3600)} h` : `${Math.round(seconds / 86_400)} days`;
}

export const tokens = (count: number) => count.toLocaleString("en");

export function when(time: string): string {
  const date = new Date(time);
  const today = date.toDateString() === new Date().toDateString();
  return date.toLocaleString([], today ? { timeStyle: "short" } : { dateStyle: "medium", timeStyle: "short" });
}

/** "global.anthropic.claude-haiku-4-5-20251001-v1:0" is too long for a table: "claude-haiku-4-5" says the same. */
export const shortModel = (id: string) => id.replace(/^(\w+\.)*/, "").replace(/(-\d{8})?(-v\d+)?(:\d+)?$/, "");
