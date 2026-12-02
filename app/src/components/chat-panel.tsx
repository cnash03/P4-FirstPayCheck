"use client";

// The chat panel: streams an answer, shows which tool produced the numbers, and turns each
// [doc pN] into a link to the redacted page. Events follow the contract in api/chat.py.
// Opens from the header button or with Cmd/Ctrl+K.

import { ArrowUpIcon, ArrowUpRightIcon, ChevronRightIcon, SparklesIcon, WrenchIcon } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { ChatFooter } from "@/components/disclaimer";
import { CitedText, PageLink } from "@/components/page-link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { ask } from "@/lib/api";
import type { ChatTurn } from "@/lib/types";

// The five questions from the proposal's Appendix A.
const SUGGESTIONS = [
  "My offer says 90k. What actually hits my account every two weeks?",
  "Should I pick the high-deductible plan with an HSA or the PPO? I rarely see a doctor.",
  "The company matches 6% of my 401(k). Should I also open a Roth IRA, and which comes first?",
  "We can buy company stock at a 15% discount. Should I?",
  "I have student loans at 4.5%. Should I pay them off faster or invest?",
];

const TOOL_NAMES: Record<string, string> = {
  search_documents: "Searched your documents",
  get_page: "Read a page",
  paycheck: "Paycheck calculator",
  benefits_cost: "Health plan cost calculator",
  contribution_order: "Contribution order calculator",
  espp: "Stock plan calculator",
  paycheck_split: "Paycheck split calculator",
  loan_vs_invest: "Loans vs. investing calculator",
  offer_compare: "Offer comparison calculator",
};

// The API refuses a single earlier message longer than this (api/main.py, Turn.content).
const MAX_TURN_CHARS = 8000;

type Tool = { id: string; name: string; args: Record<string, unknown>; result?: unknown };
type Message =
  | { role: "user"; text: string }
  | { role: "assistant"; text: string; tools: Tool[]; agent?: string; error?: string; pending: boolean };

type SearchHit = { doc: string; page: number; snippet: string };

function ToolChip({ tool }: { tool: Tool }) {
  const hits = tool.name === "search_documents" && Array.isArray(tool.result) ? (tool.result as SearchHit[]) : null;
  return (
    <details className="group rounded-xl border bg-card text-xs open:shadow-card">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2 font-medium text-muted-foreground hover:text-foreground">
        <WrenchIcon className="size-3.5 text-primary" aria-hidden />
        {TOOL_NAMES[tool.name] ?? tool.name}
        {tool.result === undefined && <span className="size-1.5 animate-pulse rounded-full bg-primary" aria-label="running" />}
        <ChevronRightIcon className="ml-auto size-3.5 transition-transform group-open:rotate-90" aria-hidden />
      </summary>
      <div className="space-y-2 border-t px-3 py-2.5">
        {hits ? (
          <ul className="space-y-1.5">
            {hits.map((hit) => (
              <li key={`${hit.doc}:${hit.page}`} className="space-x-1.5">
                <PageLink doc={hit.doc} page={hit.page} />
                <span className="text-muted-foreground">{hit.snippet}</span>
              </li>
            ))}
          </ul>
        ) : (
          <>
            <p className="font-medium text-muted-foreground">Inputs</p>
            <pre className="max-h-32 overflow-auto rounded-lg bg-muted p-2 font-mono whitespace-pre-wrap">
              {JSON.stringify(tool.args, null, 1)}
            </pre>
            <p className="font-medium text-muted-foreground">Result</p>
            <pre className="max-h-48 overflow-auto rounded-lg bg-muted p-2 font-mono whitespace-pre-wrap">
              {JSON.stringify(tool.result, null, 1)}
            </pre>
          </>
        )}
      </div>
    </details>
  );
}

function Thinking() {
  return (
    <span className="inline-flex items-center gap-1 py-2" aria-label="Thinking">
      {[0, 150, 300].map((delay) => (
        <span key={delay} className="size-1.5 animate-bounce rounded-full bg-muted-foreground/60" style={{ animationDelay: `${delay}ms` }} />
      ))}
    </span>
  );
}

export function ChatPanel() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  // Cmd/Ctrl+K opens and closes the panel from anywhere.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((value) => !value);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function send(question: string) {
    if (!question.trim() || busy) return;
    // The conversation so far, so a follow-up ("and the Denver job?") makes sense. Answers that
    // failed or are still coming are left out.
    const history: ChatTurn[] = messages
      .filter((m) => m.role === "user" || (!m.error && !m.pending && m.text))
      .map((m) => ({ role: m.role, content: m.text.slice(0, MAX_TURN_CHARS) }));
    setBusy(true);
    setDraft("");
    setMessages((all) => [
      ...all,
      { role: "user", text: question },
      { role: "assistant", text: "", tools: [], pending: true },
    ]);
    // Only the last message changes while an answer streams.
    const update = (change: (m: Extract<Message, { role: "assistant" }>) => Message) =>
      setMessages((all) => {
        const last = all[all.length - 1];
        return last.role === "assistant" ? [...all.slice(0, -1), change(last)] : all;
      });
    try {
      for await (const event of ask(question, history)) {
        if (event.type === "tool_call") {
          update((m) => ({ ...m, tools: [...m.tools, { id: event.id, name: event.name, args: event.args }] }));
        } else if (event.type === "tool_result") {
          update((m) => ({
            ...m,
            tools: m.tools.map((t) => (t.id === event.id ? { ...t, result: event.result } : t)),
          }));
        } else if (event.type === "text") {
          update((m) => ({ ...m, text: m.text + event.text }));
        } else if (event.type === "done") {
          update((m) => ({ ...m, text: event.answer, agent: event.agent, pending: false }));
        } else {
          update((m) => ({ ...m, error: event.message, pending: false }));
        }
      }
    } catch {
      update((m) => ({ ...m, error: "The answer stopped early. Try again.", pending: false }));
    } finally {
      update((m) => ({ ...m, pending: false }));
      setBusy(false);
      input.current?.focus();
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    send(draft);
  }

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button title="Ask a question (Cmd/Ctrl+K)">
          <SparklesIcon aria-hidden />
          Ask
        </Button>
      </SheetTrigger>
      <SheetContent
        className="flex flex-col gap-0 bg-background data-[side=right]:w-full data-[side=right]:sm:max-w-xl"
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          input.current?.focus();
        }}
      >
        <SheetHeader className="border-b bg-card">
          <SheetTitle className="text-base">Ask</SheetTitle>
          <SheetDescription className="sr-only">Ask a question about your plan.</SheetDescription>
        </SheetHeader>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {messages.length === 0 && (
            <div className="space-y-2">
              {SUGGESTIONS.map((question) => (
                <button
                  key={question}
                  type="button"
                  onClick={() => send(question)}
                  className="group flex w-full items-start gap-3 rounded-xl bg-card px-4 py-3 text-left text-sm shadow-card transition-all hover:-translate-y-0.5 hover:shadow-raised"
                >
                  <span className="flex-1">{question}</span>
                  <ArrowUpRightIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground transition-colors group-hover:text-primary" aria-hidden />
                </button>
              ))}
            </div>
          )}
          {messages.map((message, i) =>
            message.role === "user" ? (
              <p key={i} className="ml-auto w-fit max-w-[85%] animate-rise rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-sm text-primary-foreground">
                {message.text}
              </p>
            ) : (
              <div key={i} className="animate-rise space-y-2.5">
                {message.tools.map((tool) => (
                  <ToolChip key={tool.id} tool={tool} />
                ))}
                {message.text && (
                  <p className="rounded-2xl rounded-tl-md bg-card px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap shadow-card">
                    <CitedText text={message.text} />
                  </p>
                )}
                {message.pending && !message.text && <Thinking />}
                {message.error && (
                  <p className="rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
                    {message.error}
                  </p>
                )}
                {!message.pending && !message.error && (
                  <div className="flex flex-wrap items-center gap-2 px-1">
                    {message.agent === "stub" && (
                      <Badge variant="outline" title="Fixed templates filled from the calculators, until the agent loop lands">
                        Stub agent
                      </Badge>
                    )}
                    <ChatFooter />
                  </div>
                )}
              </div>
            ),
          )}
          <div ref={end} />
        </div>

        <form onSubmit={submit} className="border-t bg-card p-4">
          <div className="flex items-center gap-2 rounded-full border border-input bg-background py-1.5 pr-1.5 pl-4 transition-shadow focus-within:border-primary focus-within:ring-3 focus-within:ring-ring/25">
            <input
              ref={input}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Ask anything"
              aria-label="Your question"
              disabled={busy}
              className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
            />
            <Button type="submit" size="icon-sm" disabled={busy || !draft.trim()} aria-label="Send">
              <ArrowUpIcon aria-hidden />
            </Button>
          </div>
        </form>
      </SheetContent>
    </Sheet>
  );
}
