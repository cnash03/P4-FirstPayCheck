// Who the browser is signed in as, for the header of every screen.

import { currentUser, googleSignIn } from "@/lib/auth";
import { allowedHosts, requestRefusal } from "@/lib/proxy-guard";

export async function GET(request: Request) {
  const refused = requestRefusal(request.headers, allowedHosts(process.env));
  if (refused) return Response.json({ detail: refused.detail }, { status: refused.status });
  const headers = { "Cache-Control": "no-store" };
  if (!googleSignIn()) return Response.json({ signIn: "off", user: null }, { headers });
  const user = await currentUser();
  return Response.json(
    { signIn: "google", user: user && { name: user.name ?? null, email: user.email ?? null, image: user.image ?? null } },
    { headers },
  );
}
