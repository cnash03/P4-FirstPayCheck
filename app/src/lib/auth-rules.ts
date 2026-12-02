// The small decisions around sign-in, kept free of imports so `npm test` can run them.

/** The id the API files a Google account under: "google-" and the account's numeric id. */
export function googleUserId(accountId: string) {
  return `google-${accountId}`;
}

export function isGoogleUserId(id: unknown): id is string {
  return typeof id === "string" && /^google-\d{1,40}$/.test(id);
}

/**
 * Whether an email may sign in, given FIRSTPAYCHECK_ALLOWED_EMAILS: a comma-separated list of
 * addresses and "@domain" entries. No list means anyone Google lets through, so the list of
 * test users in the Google console is then the only gate.
 */
export function emailAllowed(email: string | null | undefined, allowList: string | undefined) {
  if (!email) return false;
  const entries = (allowList ?? "").split(",").map((entry) => entry.trim().toLowerCase()).filter(Boolean);
  if (entries.length === 0) return true;
  const address = email.trim().toLowerCase();
  return entries.some((entry) => (entry.startsWith("@") ? address.endsWith(entry) : address === entry));
}

/** Where to go after signing in: a path on this site only, never another site's address. */
export function safeReturnPath(from: string | null | undefined) {
  if (!from || !from.startsWith("/") || from.startsWith("//") || from.includes("\\") || from.startsWith("/signin")) {
    return "/";
  }
  return from;
}
