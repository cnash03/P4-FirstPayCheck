// The only door to the API. The browser calls /api/<route> on this server; this handler
// checks the request (src/lib/proxy-guard.ts), checks who is signed in (src/lib/auth.ts),
// adds the API token and that person's id, and passes it on. The token never reaches the
// browser, and the API accepts no one who lacks it.

import { API_ORIGIN, apiToken } from "@/lib/api-token";
import { currentUser, googleSignIn } from "@/lib/auth";
import { debugLevel, debugLog } from "@/lib/debug-log";
import { allowedHosts, refusal, upstreamUrl } from "@/lib/proxy-guard";

type Context = { params: Promise<{ path: string[] }> };

const json = (status: number, detail: string, headers?: Record<string, string>) =>
  Response.json({ detail }, { status, headers: { "Cache-Control": "no-store", ...headers } });

/** What the client reads as "the API is off": it then shows the stub data. */
const apiOff = () => json(503, "The API is not running.", { "X-FirstPaycheck-Api": "off" });

/** With the debug log on: one line for each request, and why when it never reached the API. */
async function forward(request: Request, { params }: Context) {
  const { path } = await params;
  if (!debugLevel()) return answer(request, path, {});
  const started = performance.now();
  const note: Note = {};
  const response = await answer(request, path, note);
  await debugLog("proxy", {
    method: request.method,
    path: path.join("/"),
    status: response.status,
    ms: Math.round(performance.now() - started), // to the first byte: a chat answer streams on after it
    ...note,
  });
  return response;
}

/** Why the proxy answered a request itself, for the debug log. */
type Note = { stopped?: "refused" | "sign_in_not_set_up" | "not_signed_in" | "api_off" | "token_mismatch"; why?: string };

async function answer(request: Request, path: string[], note: Note) {
  const stop = (stopped: Note["stopped"], response: Response, why?: string) => {
    Object.assign(note, { stopped }, why ? { why } : {});
    return response;
  };
  const refused = refusal(request.method, path.join("/"), request.headers, allowedHosts(process.env));
  if (refused) return stop("refused", json(refused.status, refused.detail), refused.detail);

  // Without sign-in the app is for whoever sits at this computer. Serving it under another
  // name means other people can reach it, and then they must sign in.
  if (!googleSignIn() && process.env.FIRSTPAYCHECK_APP_HOSTS) {
    return stop("sign_in_not_set_up", json(503, "Set up Google sign-in before serving the app on another host."));
  }
  const user = await currentUser();
  if (!user) return stop("not_signed_in", json(401, "Sign in to continue.", { "X-FirstPaycheck-Auth": "required" }));

  const token = await apiToken();
  if (!token) return stop("api_off", apiOff(), "no data/api_token: the API has never been started");

  // Send the API only what it needs: the token, whose files to use, the body and its type.
  // No cookies, no other headers. The id comes from the sealed session, never from the request.
  const headers: Record<string, string> = { Authorization: `Bearer ${token}`, "X-FirstPaycheck-User": user.id };
  const contentType = request.headers.get("content-type");
  if (contentType) headers["Content-Type"] = contentType;
  const hasBody = request.method !== "GET" && request.method !== "DELETE";

  let upstream: Response;
  try {
    upstream = await fetch(upstreamUrl(path, API_ORIGIN), {
      method: request.method,
      headers,
      // Passed straight through as it arrives, so a large upload is never held in memory here.
      body: hasBody ? request.body : undefined,
      duplex: "half",
      redirect: "error", // never follow a redirect with the token attached
      cache: "no-store",
    } as RequestInit & { duplex: "half" });
  } catch (error) {
    return stop("api_off", apiOff(), `no answer from ${API_ORIGIN} (${error instanceof Error ? error.name : "error"})`);
  }

  if (upstream.status === 401) {
    return stop("token_mismatch", json(502, "The app's server and the API disagree on the token. Restart both."));
  }
  const type = upstream.headers.get("content-type") ?? "application/json";
  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": type,
      // no-transform keeps the chat stream from being buffered for compression
      "Cache-Control": type.startsWith("text/event-stream") ? "no-cache, no-transform" : "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
export const DELETE = forward;
