export type AssistantRole = "buyer" | "manager";

// Only canonical paths for these screens are valid. Encoded segments, extra
// path levels, queries, fragments, and protocol-relative links are not needed.
const BUYER_PATH = /^\/(?:replenishment|orders)(?:\/[A-Za-z0-9][A-Za-z0-9_-]*)?$/;
const MANAGER_PATH = /^\/approvals(?:\/[A-Za-z0-9][A-Za-z0-9_-]*)?$/;

export function safeAssistantHref(value: unknown, role: AssistantRole): string | null {
  if (typeof value !== "string" || value !== value.trim() || value.length > 180) return null;
  const path = role === "buyer" ? BUYER_PATH : MANAGER_PATH;
  return path.test(value) ? value : null;
}
