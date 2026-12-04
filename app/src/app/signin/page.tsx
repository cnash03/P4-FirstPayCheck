"use client";

// The sign-in screen, shown when Google sign-in is set up and nobody is signed in.

import { ArrowRightIcon, LockIcon } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Button } from "@/components/ui/button";
import { safeReturnPath } from "@/lib/auth-rules";
import { signInWithGoogle } from "@/lib/session";

const ERRORS: Record<string, string> = {
  AccessDenied: "That Google account has not been given access.",
  OAuthAccountNotLinked: "That Google account could not be used.",
};

function SignIn() {
  const params = useSearchParams();
  const error = params.get("error");
  const [busy, setBusy] = useState(false);
  return (
    <div className="mx-auto mt-12 max-w-md animate-rise space-y-6 rounded-3xl bg-card p-8 shadow-raised sm:p-10">
      <h1 className="text-3xl font-semibold tracking-tight">Sign in</h1>
      {error && (
        <p role="alert" className="rounded-xl border border-destructive/30 bg-destructive/5 p-3.5 text-sm">
          {ERRORS[error] ?? "Sign-in did not finish. Try again."}
        </p>
      )}
      <Button
        size="lg"
        className="group w-full"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          signInWithGoogle(safeReturnPath(params.get("from")));
        }}
      >
        Continue with Google
        <ArrowRightIcon className="transition-transform group-hover:translate-x-0.5" aria-hidden />
      </Button>
      <p className="flex items-start gap-2 text-xs leading-relaxed text-muted-foreground">
        <LockIcon className="mt-0.5 size-3.5 shrink-0 text-success" aria-hidden />
        Only you can see your documents.
      </p>
    </div>
  );
}

export default function SignInPage() {
  return (
    <Suspense>
      <SignIn />
    </Suspense>
  );
}
