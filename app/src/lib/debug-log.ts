// Server only: the app's half of the debug log. api/debug.py has the other half and the rules.
//
// With FIRSTPAYCHECK_DEBUG set, each request that comes through the proxy leaves one line in
// data/debug.log (the file the API writes to) and in this terminal: the route, how it was
// answered, how long it took, and why when it was refused. Never a body, a header or a query.

import { appendFile, mkdir } from "node:fs/promises";
import path from "node:path";

type Env = Record<string, string | undefined>;

/** null (off), "on" or "text". The app logs the same lines at both levels. */
export function debugLevel(env: Env = process.env): "on" | "text" | null {
  const value = (env.FIRSTPAYCHECK_DEBUG ?? "").trim().toLowerCase();
  if (["", "0", "off", "false", "no"].includes(value)) return null;
  return value === "text" ? "text" : "on";
}

export async function debugLog(event: string, details: Record<string, unknown>, env: Env = process.env) {
  if (!debugLevel(env)) return;
  const line = JSON.stringify({ at: new Date().toISOString(), from: "app", event, ...details });
  console.log(`debug ${line}`);
  const folder = env.FIRSTPAYCHECK_DATA_DIR ?? path.join(process.cwd(), "..", "data");
  try {
    await mkdir(folder, { recursive: true });
    await appendFile(path.join(folder, "debug.log"), `${line}\n`, { mode: 0o600 });
  } catch {
    // The terminal has the line; a log that cannot be written must not fail the request.
  }
}
