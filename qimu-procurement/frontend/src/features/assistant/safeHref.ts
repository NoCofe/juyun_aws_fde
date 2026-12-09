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

const SOURCE_HOSTS = new Set([
  "learn.microsoft.com",
  "docs.oracle.com",
  "help.sap.com",
  "gs1.org",
  "support.gs1.org",
]);

/** Public citations are separate from in-app navigation and only open an exact publisher host. */
export function safeSourceHref(value: unknown): string | null {
  if (
    typeof value !== "string" ||
    value !== value.trim() ||
    value.includes("\\") ||
    Array.from(value).some((char) => char.charCodeAt(0) <= 32 || char.charCodeAt(0) === 127)
  ) {
    return null;
  }
  const authority = /^https:\/\/([a-z0-9.-]+)(?::443)?(?:[/?#]|$)/i.exec(value);
  if (!authority || !SOURCE_HOSTS.has(authority[1].toLowerCase())) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" &&
      SOURCE_HOSTS.has(url.hostname) &&
      !url.port &&
      !url.username &&
      !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}
