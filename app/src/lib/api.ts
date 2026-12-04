// The API client. Every read tries the API first and falls back to the stub JSON in
// public/stubs/ when the API is off, so each screen still loads. Writes need the API.
//
// Nothing here touches localStorage or sessionStorage: responses live in memory only, so no
// document text is ever kept in browser storage.

import type {
  ChatEvent,
  ChatTurn,
  Field,
  FieldValue,
  IngestSummary,
  PageText,
  Plan,
  Profile,
  WhatIf,
} from "./types";

// The browser never calls the API itself. It calls /api/... on the app's own server, which
// checks the request and adds the API token (src/app/api/[...path]/route.ts).
export const API_URL = "/api";
// Marks a request as the app's own; a page on another site cannot send it (src/lib/proxy-guard.ts).
const APP_HEADERS = { "X-FirstPaycheck-App": "1" };

// ---- is the API up? ----

export type ApiStatus = "unknown" | "live" | "stub";
let status: ApiStatus = "unknown";
const listeners = new Set<() => void>();

function setStatus(next: ApiStatus) {
  if (next === status) return;
  status = next;
  listeners.forEach((listener) => listener());
}

export function subscribeToStatus(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export const getStatus = () => status;

// ---- errors ----

/** The API answered with an error. `message` is its `detail`, ready to show. */
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** A write was tried while the API is off. */
export class ApiOffError extends Error {
  constructor() {
    super("The API is off, so nothing can be saved. Start it with: uvicorn api.main:app");
  }
}

function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => `${(d.loc ?? []).join(".")}: ${d.msg}`).join("; ");
  }
  return "The request failed.";
}

// ---- requests ----

type Init = Omit<RequestInit, "headers"> & { headers?: Record<string, string> };

/** The response, or null when the API cannot be reached (the app's server says so with a 503). */
async function call(path: string, init?: Init): Promise<Response | null> {
  try {
    const response = await fetch(API_URL + path, { ...init, headers: { ...APP_HEADERS, ...init?.headers } });
    if (response.status === 503 && response.headers.get("X-FirstPaycheck-Api") === "off") {
      setStatus("stub");
      return null;
    }
    if (response.status === 401 && response.headers.get("X-FirstPaycheck-Auth") === "required") {
      // The session ended (or never started): go and sign in, then come back here. A full page
      // load on purpose, so every cached response from the old session is dropped.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign(`/signin?from=${encodeURIComponent(window.location.pathname)}`);
    }
    setStatus("live");
    return response;
  } catch {
    setStatus("stub");
    return null;
  }
}

async function read<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, body.detail === undefined ? `The API failed (${response.status}).` : detailText(body.detail));
  }
  return response.json();
}

const stubCache = new Map<string, Promise<unknown>>();

function stub<T>(file: string): Promise<T> {
  if (!stubCache.has(file)) {
    stubCache.set(
      file,
      fetch(`/stubs/${file}`).then((r) => r.json()),
    );
  }
  return stubCache.get(file) as Promise<T>;
}

const STUB_FILES: Record<string, string> = {
  "/disclaimer": "disclaimer.json",
  "/glossary": "glossary.json",
  "/quiz/options": "quiz-options.json",
  "/documents": "documents.json",
  "/fields": "fields.json",
  "/profile": "profile.json",
  "/plan": "plan.json",
};

async function stubFor<T>(path: string): Promise<T> {
  if (path in STUB_FILES) return stub<T>(STUB_FILES[path]);
  const page = path.match(/^\/documents\/(.+)\/pages\/(\d+)$/);
  if (page) {
    const pages = await stub<Record<string, PageText>>("pages.json");
    const found = pages[`${decodeURIComponent(page[1])}:${page[2]}`];
    if (!found) throw new ApiError(404, "That page is not in the sample data.");
    return found as T;
  }
  throw new ApiError(404, `No sample data for ${path}.`);
}

/** GET a path; the stub JSON when the API is off. Used as the SWR fetcher. */
export async function get<T>(path: string): Promise<T> {
  const response = await call(path);
  return response ? read<T>(response) : stubFor<T>(path);
}

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await call(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response) throw new ApiOffError();
  return read<T>(response);
}

// ---- who is signed in ----

export type Me = {
  signIn: "off" | "google";
  user: { name: string | null; email: string | null; image: string | null } | null;
};

/** Whether Google sign-in is on, and who is signed in. Asked of the app's own server, not the API. */
export async function getMe(): Promise<Me> {
  const response = await fetch("/api/me", { headers: APP_HEADERS });
  if (!response.ok) throw new ApiError(response.status, "Could not check who is signed in.");
  return response.json();
}

// ---- documents and fields ----

export const pagePath = (doc: string, page: number) => `/documents/${encodeURIComponent(doc)}/pages/${page}`;

export async function uploadDocument(file: File): Promise<IngestSummary> {
  const form = new FormData();
  form.append("file", file);
  const response = await call("/documents", { method: "POST", body: form });
  if (!response) throw new ApiOffError();
  return read<IngestSummary>(response);
}

export const loadSamples = () => send<IngestSummary[]>("POST", "/documents/samples");

export const removeDocument = (doc: string) => send<{ ok: boolean }>("DELETE", `/documents/${encodeURIComponent(doc)}`);

export const confirmFields = (fields: { id: string; value?: FieldValue }[]) =>
  send<Field[]>("POST", "/fields/confirm", { fields });

export const startOver = () => send<{ ok: boolean }>("DELETE", "/data");

// ---- profile and plan ----

export const saveProfile = (changes: Partial<Profile>) => send<Profile>("PATCH", "/profile", changes);

type SliderStub = Record<string, Pick<Plan, "controls"> & { sections: Partial<Plan["sections"]> }>;

/** With the API off, the 401(k) control moves in steps this big (api/make_stubs.py STUB_STEP). */
export const STUB_STEP_401K = 1000;

/** The plan with some profile keys changed, nothing saved. With the API off only the 401(k) slider moves. */
export async function whatIf(changes: WhatIf): Promise<Plan> {
  const response = await call("/plan/what-if", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
  if (response) return read<Plan>(response);
  const plan = await stub<Plan>("plan.json");
  const dollars = changes.retirement_401k_per_year;
  if (dollars == null) return plan;
  const stops = await stub<SliderStub>("what-if-401k.json");
  // The saved stops are STUB_STEP_401K apart, plus the limit itself: use the one asked for, or the nearest below.
  const stop = stops[String(dollars)] ?? stops[String(dollars - (dollars % STUB_STEP_401K))];
  if (!stop) return plan;
  return { ...plan, controls: stop.controls, sections: { ...plan.sections, ...stop.sections } };
}

// ---- chat ----

type StubChat = { question: string; events: ChatEvent[] }[];

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** The API takes at most this many earlier messages (api/main.py, Question.history). */
export const CHAT_HISTORY_LIMIT = 20;

/** Ask a question after the conversation so far; yields the agent's events as they arrive (the
 * contract in api/chat.py). history is kept in memory by the chat panel, never in browser storage. */
export async function* ask(question: string, history: ChatTurn[] = []): AsyncGenerator<ChatEvent> {
  const response = await call("/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, history: history.slice(-CHAT_HISTORY_LIMIT) }),
  });
  if (!response) {
    yield* stubAnswer(question);
    return;
  }
  if (!response.ok || !response.body) {
    yield { type: "error", message: "The chat request failed." };
    return;
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const messages = buffer.split("\n\n");
    buffer = messages.pop() ?? "";
    for (const message of messages) {
      if (message.startsWith("data: ")) yield JSON.parse(message.slice(6)) as ChatEvent;
    }
  }
}

async function* stubAnswer(question: string): AsyncGenerator<ChatEvent> {
  const saved = await stub<StubChat>("chat.json");
  const match = saved.find((entry) => entry.question === question.trim());
  if (!match) {
    yield {
      type: "error",
      message: "The API is off, so only the suggested questions have saved answers. Start the API to ask your own.",
    };
    return;
  }
  for (const event of match.events) {
    if (event.type === "done") {
      for (const piece of event.answer.match(/\S+\s*/g) ?? []) {
        yield { type: "text", text: piece };
        await pause(8);
      }
    }
    yield event;
  }
}
