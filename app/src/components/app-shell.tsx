"use client";

// The frame around every screen: the steps with their progress, the chat button, who is
// signed in, the notice that sample data is showing when the API is off, and the disclaimer.

import { BookOpenIcon, CheckIcon, LogOutIcon, TriangleAlertIcon, WalletIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { ChatPanel } from "@/components/chat-panel";
import { PlanDisclaimer } from "@/components/disclaimer";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useApiStatus, useMe, usePlan } from "@/lib/hooks";
import { signOut } from "@/lib/session";
import type { Plan } from "@/lib/types";
import { cn } from "@/lib/utils";

const STEPS = [
  { href: "/documents", label: "Documents", done: (r: Plan["ready"]) => r.fields_total > 0 && r.fields_confirmed === r.fields_total },
  { href: "/quiz", label: "Quiz", done: (r: Plan["ready"]) => r.quiz },
  { href: "/dashboard", label: "Your plan", done: () => false },
  { href: "/checklist", label: "Checklist", done: () => false },
];

function Brand() {
  return (
    <Link href="/" className="flex items-center gap-2.5 text-[1.05rem] font-semibold tracking-tight">
      <span className="grid size-8 place-items-center rounded-[10px] bg-primary text-primary-foreground">
        <WalletIcon className="size-4" aria-hidden />
      </span>
      FirstPaycheck
    </Link>
  );
}

/** The four steps as one pill bar: a tick on finished steps, the current one filled. */
function Steps({ className }: { className?: string }) {
  const pathname = usePathname();
  const { data: plan } = usePlan();
  return (
    <nav aria-label="Steps" className={cn("items-center gap-1 rounded-full bg-card/80 p-1 shadow-card", className)}>
      {STEPS.map((step, i) => {
        const active = pathname === step.href;
        const done = plan ? step.done(plan.ready) : false;
        return (
          <Link
            key={step.href}
            href={step.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-2 rounded-full py-1.5 pr-3.5 pl-2 text-sm font-medium whitespace-nowrap transition-colors",
              active ? "bg-primary text-primary-foreground shadow-button" : "text-muted-foreground hover:bg-muted hover:text-foreground",
            )}
          >
            <span
              className={cn(
                "grid size-5 place-items-center rounded-full text-[0.7rem] font-semibold",
                active ? "bg-white/25" : done ? "bg-success text-white" : "bg-muted text-muted-foreground",
              )}
            >
              {done ? <CheckIcon className="size-3" aria-label="Done" /> : i + 1}
            </span>
            {step.label}
          </Link>
        );
      })}
    </nav>
  );
}

/** Who is signed in, with a way out. Nothing when Google sign-in is off. */
function Account() {
  const { data: me } = useMe();
  if (me?.signIn !== "google" || !me.user) return null;
  const name = me.user.name ?? me.user.email ?? "Account";
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={`Account: ${name}`}
        className="rounded-full outline-none transition-shadow hover:shadow-raised focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <Avatar className="size-9">
          {me.user.image && <AvatarImage src={me.user.image} alt="" referrerPolicy="no-referrer" />}
          <AvatarFallback className="bg-accent text-sm font-semibold text-accent-foreground">
            {name.slice(0, 1).toUpperCase()}
          </AvatarFallback>
        </Avatar>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuLabel className="space-y-0.5">
          <p className="truncate text-sm font-medium text-foreground">{name}</p>
          {me.user.email && <p className="truncate text-xs font-normal text-muted-foreground">{me.user.email}</p>}
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => signOut()}>
          <LogOutIcon aria-hidden />
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const status = useApiStatus();

  // The sign-in screen stands alone: no steps, no chat, no data to disclaim.
  if (pathname === "/signin") {
    return (
      <div className="relative flex min-h-full flex-col">
        <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 -z-10 h-96 page-wash" />
        <header className="mx-auto flex h-16 w-full max-w-6xl items-center px-5">
          <Brand />
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-5 py-8">{children}</main>
      </div>
    );
  }

  return (
    <div className="relative flex min-h-full flex-col">
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 -z-10 h-96 page-wash" />

      <header className="sticky top-0 z-20 border-b border-border/60 bg-background/80 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-5 px-5">
          <Brand />
          <Steps className="ml-2 hidden lg:flex" />
          <div className="ml-auto flex items-center gap-2">
            <Link
              href="/glossary"
              aria-current={pathname === "/glossary" ? "page" : undefined}
              aria-label="Glossary"
              className={cn(
                "flex items-center gap-1.5 rounded-full px-2.5 py-1.5 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground sm:px-3",
                pathname === "/glossary" && "bg-muted text-foreground",
              )}
            >
              <BookOpenIcon className="size-4" aria-hidden />
              {/* The word needs room; on a small screen the icon stands alone. */}
              <span className="hidden sm:inline">Glossary</span>
            </Link>
            <ChatPanel />
            <Account />
          </div>
        </div>
        <div className="overflow-x-auto px-5 pb-3 lg:hidden">
          <Steps className="inline-flex" />
        </div>
      </header>

      {status === "stub" && (
        <div role="status" className="border-b border-amber-200 bg-amber-50 text-amber-950">
          <p className="mx-auto flex max-w-6xl flex-wrap items-center gap-2 px-5 py-2 text-sm">
            <TriangleAlertIcon className="size-4 shrink-0" aria-hidden />
            Sample data. To save, start the API:
            <code className="rounded bg-amber-100 px-1.5 py-0.5 font-mono text-xs">uvicorn api.main:app</code>
          </p>
        </div>
      )}

      <main className="mx-auto w-full max-w-6xl flex-1 space-y-8 px-5 py-10">{children}</main>

      <footer className="border-t border-border/70 bg-card/60">
        <div className="mx-auto max-w-6xl px-5 py-5">
          <PlanDisclaimer />
        </div>
      </footer>
    </div>
  );
}
