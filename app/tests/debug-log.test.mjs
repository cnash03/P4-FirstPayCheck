// The app's half of the debug log: run with `npm test`.
import assert from "node:assert/strict";
import { mkdtemp, readFile, stat } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";

import { debugLevel, debugLog } from "../src/lib/debug-log.ts";

test("off unless asked for", async () => {
  for (const value of [undefined, "", "0", "off", "false", "no"]) assert.equal(debugLevel({ FIRSTPAYCHECK_DEBUG: value }), null);
  assert.equal(debugLevel({ FIRSTPAYCHECK_DEBUG: "1" }), "on");
  assert.equal(debugLevel({ FIRSTPAYCHECK_DEBUG: "true" }), "on");
  assert.equal(debugLevel({ FIRSTPAYCHECK_DEBUG: " Text " }), "text");

  const folder = await mkdtemp(path.join(os.tmpdir(), "firstpaycheck-"));
  await debugLog("proxy", { path: "plan" }, { FIRSTPAYCHECK_DATA_DIR: folder });
  await assert.rejects(stat(path.join(folder, "debug.log")));
});

test("one JSON line per event, in a file only this account can read", async (t) => {
  t.mock.method(console, "log", () => {});
  const folder = await mkdtemp(path.join(os.tmpdir(), "firstpaycheck-"));
  const env = { FIRSTPAYCHECK_DEBUG: "1", FIRSTPAYCHECK_DATA_DIR: path.join(folder, "data") };
  await debugLog("proxy", { method: "GET", path: "plan", status: 200, ms: 4 }, env);
  await debugLog("proxy", { method: "POST", path: "documents", status: 403, stopped: "refused" }, env);

  const file = path.join(folder, "data", "debug.log");
  const lines = (await readFile(file, "utf8")).trim().split("\n").map((line) => JSON.parse(line));
  assert.deepEqual(lines.map(({ from, event, path, status }) => [from, event, path, status]), [
    ["app", "proxy", "plan", 200],
    ["app", "proxy", "documents", 403],
  ]);
  assert.equal(lines[1].stopped, "refused");
  assert.ok(!Number.isNaN(Date.parse(lines[0].at)));
  assert.equal((await stat(file)).mode & 0o077, 0);
});
