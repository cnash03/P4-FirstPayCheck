// Server only: Google sign-in. Never import this from a client component.
//
// Sign-in is on when AUTH_GOOGLE_ID and AUTH_GOOGLE_SECRET are set (app/.env.local). Then
// every page and every /api call needs a signed-in Google account, and each account gets its
// own documents and profile. Without them the app runs as before: one local user, no sign-in,
// reachable from this computer only.
//
// Who may sign in is decided in the Google console (the OAuth app's test users), and, if
// FIRSTPAYCHECK_ALLOWED_EMAILS is set, by that list too.

import { randomBytes } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";

import { getServerSession, type NextAuthOptions } from "next-auth";
import GoogleProvider from "next-auth/providers/google";

import { emailAllowed, googleUserId, isGoogleUserId } from "./auth-rules";

declare module "next-auth" {
  interface Session {
    uid?: string;
  }
}
declare module "next-auth/jwt" {
  interface JWT {
    uid?: string;
  }
}

/** The user when nobody signs in: the files directly in data/. */
export const LOCAL_USER = "local";
const SESSION_HOURS = 12;

// next-auth builds the Google callback address from this. Change it if the app is not opened
// at http://localhost:3000, and register the same address in the Google console.
process.env.NEXTAUTH_URL ??= "http://localhost:3000";

export function googleSignIn() {
  return Boolean(process.env.AUTH_GOOGLE_ID && process.env.AUTH_GOOGLE_SECRET);
}

/**
 * The key that seals the session cookie: AUTH_SECRET, or a random one kept in
 * data/session_secret (git-ignored, readable by you only) so there is nothing to set up.
 */
export async function sessionSecret(): Promise<string> {
  const fromEnv = process.env.AUTH_SECRET ?? process.env.NEXTAUTH_SECRET;
  if (fromEnv) return fromEnv;
  const folder = process.env.FIRSTPAYCHECK_DATA_DIR ?? path.join(process.cwd(), "..", "data");
  const file = path.join(folder, "session_secret");
  try {
    const saved = (await readFile(file, "utf8")).trim();
    if (saved) return saved;
  } catch {
    // not created yet
  }
  await mkdir(folder, { recursive: true });
  try {
    await writeFile(file, randomBytes(32).toString("base64url") + "\n", { mode: 0o600, flag: "wx" });
  } catch {
    // another request created it first
  }
  return (await readFile(file, "utf8")).trim();
}

export async function authOptions(): Promise<NextAuthOptions> {
  return {
    secret: await sessionSecret(),
    // The session is a sealed cookie; nothing about who signed in is stored on disk.
    session: { strategy: "jwt", maxAge: SESSION_HOURS * 60 * 60 },
    providers: [
      GoogleProvider({
        clientId: process.env.AUTH_GOOGLE_ID ?? "",
        clientSecret: process.env.AUTH_GOOGLE_SECRET ?? "",
      }),
    ],
    pages: { signIn: "/signin", error: "/signin" },
    callbacks: {
      // Runs once Google has confirmed the account. A false sends the person back with AccessDenied.
      async signIn({ account, profile }) {
        if (account?.provider !== "google") return false;
        const google = profile as { email?: string; email_verified?: boolean } | undefined;
        return google?.email_verified === true && emailAllowed(google.email, process.env.FIRSTPAYCHECK_ALLOWED_EMAILS);
      },
      async jwt({ token, account }) {
        if (account) token.uid = googleUserId(account.providerAccountId);
        return token;
      },
      async session({ session, token }) {
        session.uid = token.uid;
        return session;
      },
    },
  };
}

export type CurrentUser = { id: string; name?: string | null; email?: string | null; image?: string | null };

/** Who is asking: the signed-in Google account, the local user when sign-in is off, or null. */
export async function currentUser(): Promise<CurrentUser | null> {
  if (!googleSignIn()) return { id: LOCAL_USER };
  const session = await getServerSession(await authOptions());
  if (!session || !isGoogleUserId(session.uid)) return null;
  return { id: session.uid, name: session.user?.name, email: session.user?.email, image: session.user?.image };
}
