import type { CopilotUIAction } from "@/features/copilot/types/copilot";

const ALLOWED_ROUTE_PREFIXES = [
  "/dashboard",
  "/tenders",
  "/benchmarks",
  "/workspace",
  "/settings",
  "/hypercore",
  "/docs",
];

export function isAuthorizedSafeRoute(route: string): boolean {
  if (!route || typeof route !== "string") return false;
  const trimmed = route.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes("..")) {
    return false;
  }
  if (/javascript:|data:|vbscript:/i.test(trimmed)) return false;
  return ALLOWED_ROUTE_PREFIXES.some(
    (prefix) => trimmed === prefix || trimmed.startsWith(`${prefix}/`) || trimmed.startsWith(`${prefix}?`)
  );
}

export function validateActionForExecution(action: CopilotUIAction): {
  allowed: boolean;
  reason?: string;
} {
  if (!isAuthorizedSafeRoute(action.target_route)) {
    return { allowed: false, reason: `Blocked unsafe route target: ${action.target_route}` };
  }
  return { allowed: true };
}
