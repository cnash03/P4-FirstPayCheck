// Server only: the secret the API asks for. Never import this from a client component.
//
// The API writes a random token to data/api_token the first time it starts (api/security.py).
// This server reads it on each request, so a restarted API with a new token keeps working.
// FIRSTPAYCHECK_API_TOKEN, set for both processes, replaces the file.

import { readFile } from "node:fs/promises";
import path from "node:path";

export const API_ORIGIN = process.env.FIRSTPAYCHECK_API_URL ?? "http://127.0.0.1:8000";

/** The token, or null when the API has never been started on this machine. */
export async function apiToken(): Promise<string | null> {
  if (process.env.FIRSTPAYCHECK_API_TOKEN) return process.env.FIRSTPAYCHECK_API_TOKEN;
  const folder = process.env.FIRSTPAYCHECK_DATA_DIR ?? path.join(process.cwd(), "..", "data");
  try {
    return (await readFile(path.join(folder, "api_token"), "utf8")).trim() || null;
  } catch {
    return null;
  }
}
