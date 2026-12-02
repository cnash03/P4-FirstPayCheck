// Which requests the app's server passes on to the API (src/app/api/[...path]/route.ts).
//
// The API trusts whoever holds its token, and this server holds it, so this is the gate
// for browsers. (Who the person is comes after this gate: src/lib/auth.ts.) A request is
// passed on only if:
//   1. its Host names this computer (a page whose own domain points at 127.0.0.1 is refused),
//   2. it carries the X-FirstPaycheck-App header, which a page on another site cannot add
//      without a preflight this server never grants,
//   3. the browser says it comes from this same origin, where the browser says anything, and
//   4. it is one of the routes the app uses, with the method the app uses.
//
// Plain TypeScript with no imports, so `npm test` can run it under Node directly.

export const APP_HEADER = "x-firstpaycheck-app";
export const LOCAL_HOSTS = ["localhost", "127.0.0.1", "::1"];
// The API's own limit (api/settings.py); change both together. A benefits guide full of
// pictures can run past 50 MB.
export const MAX_UPLOAD_MB = 200;
// The request is a little bigger than the file: the form around it adds some bytes.
const MAX_REQUEST_BYTES = (MAX_UPLOAD_MB + 1) * 1024 * 1024;

/** The API routes the app calls. Anything else, /docs and /search included, is not passed on. */
const ROUTES: [string, RegExp][] = [
  ["GET", /^(disclaimer|glossary|quiz\/options|documents|fields|profile|plan)$/],
  ["GET", /^documents\/[^/]+\/pages\/\d+$/],
  ["POST", /^(documents|documents\/samples|fields\/confirm|plan\/what-if|chat)$/],
  ["PATCH", /^profile$/],
  ["DELETE", /^(data|documents\/[^/]+)$/],
];

export type Refusal = { status: number; detail: string };
type Headers = { get(name: string): string | null };

/** "localhost:3000" -> "localhost", "[::1]:3000" -> "::1". */
export function hostName(host: string) {
  const value = host.trim().toLowerCase();
  if (value.startsWith("[")) return value.slice(1).split("]")[0];
  return value.split(":")[0];
}

export function allowedHosts(env: Record<string, string | undefined> = {}) {
  const custom = env.FIRSTPAYCHECK_APP_HOSTS;
  return custom ? custom.split(",").map((h) => h.trim().toLowerCase()).filter(Boolean) : LOCAL_HOSTS;
}

/** Checks 1 to 3: is this the app's own page asking, on this computer? null when it is. */
export function requestRefusal(headers: Headers, hosts: string[] = LOCAL_HOSTS): Refusal | null {
  const host = headers.get("host") ?? "";
  if (!hosts.includes(hostName(host))) return { status: 400, detail: "Unknown Host header." };

  if (headers.get(APP_HEADER) !== "1") return { status: 403, detail: "Only the FirstPaycheck app can call this." };

  const site = headers.get("sec-fetch-site");
  if (site !== null && site !== "same-origin") return { status: 403, detail: "Cross-site requests are refused." };

  const origin = headers.get("origin");
  if (origin !== null) {
    let originHost: string | null = null;
    try {
      originHost = new URL(origin).host.toLowerCase();
    } catch {
      // "null" and other unparseable origins fall through to the refusal below
    }
    if (originHost !== host.trim().toLowerCase()) return { status: 403, detail: "Cross-site requests are refused." };
  }
  return null;
}

/** null when the request may be passed on to the API; otherwise the status and reason to answer with. */
export function refusal(method: string, path: string, headers: Headers, hosts: string[] = LOCAL_HOSTS): Refusal | null {
  const refused = requestRefusal(headers, hosts);
  if (refused) return refused;

  if (!ROUTES.some(([allowed, pattern]) => allowed === method && pattern.test(path))) {
    return { status: 404, detail: "Not a route the app uses." };
  }

  const length = Number(headers.get("content-length") ?? 0);
  if (length > MAX_REQUEST_BYTES) return { status: 413, detail: `It is over ${MAX_UPLOAD_MB} MB.` };
  return null;
}

/**
 * The API URL for a path. Only the path of the API's own address is set, from encoded
 * segments, so nothing in a request can change the server the token goes to. (Building it
 * as text would let an empty first segment turn "//host/x" into another host.)
 */
export function upstreamUrl(segments: string[], apiOrigin: string) {
  const url = new URL(apiOrigin);
  url.pathname = "/" + segments.filter(Boolean).map(encodeURIComponent).join("/");
  url.search = "";
  url.hash = "";
  return url.toString();
}
