// Sends anyone who is not signed in to the sign-in page, when Google sign-in is set up.
//
// This is the polite redirect, not the lock: pages hold no personal data. The lock is in
// src/app/api/[...path]/route.ts, which checks the session before every call to the API.

import { getToken } from "next-auth/jwt";
import { NextResponse, type NextRequest } from "next/server";

import { googleSignIn, sessionSecret } from "@/lib/auth";

/** An address on the site the browser is actually using (its Host), not the one the server listens on. */
function here(request: NextRequest, pathAndQuery: string) {
  return new URL(pathAndQuery, `${request.nextUrl.protocol}//${request.headers.get("host")}`);
}

export async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const onSignIn = pathname === "/signin";
  if (!googleSignIn()) return onSignIn ? NextResponse.redirect(here(request, "/")) : NextResponse.next();

  const token = await getToken({ req: request, secret: await sessionSecret() });
  const signedIn = typeof token?.uid === "string";
  if (!signedIn && !onSignIn) {
    return NextResponse.redirect(here(request, `/signin?from=${encodeURIComponent(pathname + search)}`));
  }
  if (signedIn && onSignIn) return NextResponse.redirect(here(request, "/"));
  return NextResponse.next();
}

// Pages only: not /api (it does its own check, and uploads should not pass through here),
// not Next's own files, not the sample data.
export const config = {
  matcher: ["/((?!api/|_next/|stubs/|favicon.ico).*)"],
};
