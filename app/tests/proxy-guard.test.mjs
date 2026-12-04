// The gate in front of the API token: run with `npm test`.
import assert from "node:assert/strict";
import { test } from "node:test";

import { allowedHosts, hostName, refusal, upstreamUrl } from "../src/lib/proxy-guard.ts";

const headers = (values) => ({ get: (name) => values[name] ?? null });
/** What the app's own fetch sends from a page on localhost:3000. */
const fromApp = (extra = {}) =>
  headers({ host: "localhost:3000", "x-firstpaycheck-app": "1", "sec-fetch-site": "same-origin", ...extra });

test("the app's own requests pass, for every route it uses", () => {
  const used = [
    ["GET", "disclaimer"], ["GET", "glossary"], ["GET", "quiz/options"], ["GET", "documents"],
    ["GET", "fields"], ["GET", "profile"], ["GET", "plan"], ["GET", "documents/benefits_guide.pdf/pages/4"],
    ["GET", "documents/my offer.pdf/pages/12"],
    ["POST", "documents"], ["POST", "documents/samples"], ["POST", "fields/confirm"],
    ["POST", "plan/what-if"], ["POST", "chat"], ["PATCH", "profile"], ["DELETE", "data"],
    ["DELETE", "documents/benefits_guide.pdf"], ["DELETE", "documents/my offer.pdf"],
  ];
  for (const [method, path] of used) assert.equal(refusal(method, path, fromApp()), null, `${method} ${path}`);
  // A write also carries Origin, which must be this same origin.
  assert.equal(refusal("PATCH", "profile", fromApp({ origin: "http://localhost:3000" })), null);
  assert.equal(refusal("GET", "plan", headers({ host: "127.0.0.1:3000", "x-firstpaycheck-app": "1" })), null);
  assert.equal(refusal("GET", "plan", headers({ host: "[::1]:3000", "x-firstpaycheck-app": "1" })), null);
});

test("a request without the app header is refused: address bar, curl, a form on another site", () => {
  const plain = headers({ host: "localhost:3000" });
  assert.equal(refusal("GET", "fields", plain)?.status, 403);
  assert.equal(refusal("POST", "documents/samples", plain)?.status, 403);
  assert.equal(refusal("GET", "fields", headers({ host: "localhost:3000", "x-firstpaycheck-app": "yes" }))?.status, 403);
});

test("a page on another site is refused even if it adds the header", () => {
  for (const site of ["cross-site", "same-site", "none"]) {
    assert.equal(refusal("GET", "fields", fromApp({ "sec-fetch-site": site }))?.status, 403, site);
  }
  for (const origin of ["http://evil.example", "http://localhost:4000", "https://localhost:3000.evil.example", "null"]) {
    assert.equal(refusal("PATCH", "profile", fromApp({ origin }))?.status, 403, origin);
  }
});

test("a foreign Host is refused (DNS rebinding), whatever else it sends", () => {
  for (const host of ["evil.example", "evil.example:3000", "localhost.evil.example:3000", "192.168.1.20:3000", ""]) {
    assert.equal(refusal("GET", "fields", fromApp({ host }))?.status, 400, host);
  }
  assert.equal(refusal("GET", "fields", headers({ "x-firstpaycheck-app": "1" }))?.status, 400);
});

test("only the routes and methods the app uses are passed on", () => {
  const refusedRoutes = [
    ["GET", "docs"], ["GET", "openapi.json"], ["GET", "health"], ["GET", "search"], ["GET", "data"],
    ["DELETE", "profile"], ["DELETE", "documents"], ["DELETE", "documents/a.pdf/pages/1"], ["DELETE", "documents/a/b"],
    ["POST", "profile"], ["PUT", "profile"], ["GET", "chat"],
    ["GET", "documents/a.pdf/pages/x"], ["GET", "documents/a/b/pages/1"], ["GET", "documents/a.pdf/pages/1/extra"],
    ["GET", "../data/api_token"], ["GET", ""],
  ];
  for (const [method, path] of refusedRoutes) assert.equal(refusal(method, path, fromApp())?.status, 404, `${method} ${path}`);
});

test("an oversized upload is refused before it is read", () => {
  const mb = 1024 * 1024;
  assert.deepEqual(refusal("POST", "documents", fromApp({ "content-length": String(260 * mb) })), {
    status: 413,
    detail: "It is over 200 MB.",
  });
  // A picture-heavy benefits guide, and a file right at the limit with its form wrapping, both pass.
  for (const size of [1 * mb, 60 * mb, 200 * mb + 2000]) {
    assert.equal(refusal("POST", "documents", fromApp({ "content-length": String(size) })), null, String(size));
  }
});

test("the token can only go to the API's own address", () => {
  const api = "http://127.0.0.1:8000";
  assert.equal(upstreamUrl(["plan"], api), "http://127.0.0.1:8000/plan");
  assert.equal(upstreamUrl(["documents", "my offer.pdf", "pages", "2"], api), "http://127.0.0.1:8000/documents/my%20offer.pdf/pages/2");
  for (const tricky of [["", "evil.example", "x"], ["@evil.example"], ["..", "..", "x"], ["http://evil.example"], ["a?b=c#d"]]) {
    assert.equal(new URL(upstreamUrl(tricky, api)).origin, api, tricky.join("/"));
  }
});

test("host names", () => {
  assert.equal(hostName("LocalHost:3000"), "localhost");
  assert.equal(hostName("[::1]:3000"), "::1");
  assert.deepEqual(allowedHosts({}), ["localhost", "127.0.0.1", "::1"]);
  assert.deepEqual(allowedHosts({ FIRSTPAYCHECK_APP_HOSTS: "paycheck.test, Demo.local" }), ["paycheck.test", "demo.local"]);
});

test("every answer carries the headers that keep the app out of another site's frame", async () => {
  const { default: config } = await import("../next.config.ts");
  const [rule] = await config.headers();
  const sent = Object.fromEntries(rule.headers.map((h) => [h.key, h.value]));
  assert.equal(rule.source, "/:path*");
  assert.equal(sent["X-Frame-Options"], "DENY");
  assert.equal(sent["Content-Security-Policy"], "frame-ancestors 'none'");
  assert.equal(sent["X-Content-Type-Options"], "nosniff");
  assert.equal(sent["Referrer-Policy"], "no-referrer");
  assert.equal(config.poweredByHeader, false);
});
