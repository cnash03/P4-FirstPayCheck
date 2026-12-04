// Google sign-in's own routes (/api/auth/signin, /api/auth/callback/google, /api/auth/signout),
// handled by next-auth. They exist only when sign-in is set up (src/lib/auth.ts).

import NextAuth from "next-auth";
import type { NextRequest } from "next/server";

import { authOptions, googleSignIn } from "@/lib/auth";

type Context = { params: Promise<{ nextauth: string[] }> };

async function handler(request: NextRequest, context: Context) {
  if (!googleSignIn()) return Response.json({ detail: "Sign-in is not set up." }, { status: 404 });
  return NextAuth(request, context, await authOptions());
}

export { handler as GET, handler as POST };
