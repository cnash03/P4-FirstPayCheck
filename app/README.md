# App

Owner: User-facing app (Kaelem).

The Next.js app: upload and confirm, the six-question quiz, the plan dashboard with what-if
sliders, the deadline checklist, the glossary and the chat panel. Built on shadcn/ui components
and Recharts.

    npm install
    npm run dev          # http://localhost:3000
    npm test             # the gate in front of the API token, and the sign-in rules
    npm run lint
    npm run build

Start the API too (`uvicorn api.main:app` from the repo root). **With the API off, every screen
loads from the stub JSON** in `public/stubs/`, a banner says so, and saving is turned off. The
401(k) slider still moves, from pre-computed stops.

## Screens

| Route | Screen |
|---|---|
| `/documents` | Drop any number of PDFs, or load the samples. Each value read from a document is listed with a link to its redacted page, and is confirmed or corrected here: a number or a date is retyped, a choice is picked again, and a value in several parts (a match formula, a stock grant) is typed in instead. Groups fold away as they are finished. Files that could not be added stay listed with the reason; a scan and a value two documents disagree on are flagged; a document can be removed. A document that gave fewer values than expected says why on its card and where to type them in (a benefits overview that describes its plans in sentences, for one). A stock award document, or an offer letter that states one, gives the stock grant. A Pay card holds what you type in yourself: salary and pay frequency when no document states them (no offer letter), a start date, an expected yearly bonus and how often it is paid, and extra pay that comes with every check. Under it, "Not in your documents?" takes health plans, the 401(k) match, the stock purchase plan's terms, a stock grant (RSUs), more bonuses (a second yearly one, a one-time signing or relocation payment) and the enrollment deadline; a typed value is used ahead of the documents and shows as "Typed by you" instead of a page link. |
| `/quiz` | Six questions, one at a time, then a review: filing status, city, who is covered, doctor visits, emergency fund, student loans. |
| `/dashboard` | Take-home pay line by line, the paycheck split, the bonuses after withholding (when any were typed in), when money arrives month by month from the start date, health plans by yearly cost, the contribution order, the stock purchase plan (ESPP), and a stock grant (RSUs) when one was typed in. |
| `/checklist` | The enrollment deadline with its page link, and what is left to do. |
| `/glossary` | The beginner glossary. |
| chat (every screen, or Cmd/Ctrl+K) | Answers with page links and the calculator behind each number. |
| `/signin` | Only when Google sign-in is set up. |

## Sign in with Google (optional)

Without any setup the app has no sign-in: it is for whoever sits at this computer, and it only
listens on this computer. Add Google sign-in and every screen and every API call needs a
signed-in Google account, **each account gets its own documents and profile**, and who may
sign in is managed from the Google console.

1. In the [Google Cloud console](https://console.cloud.google.com/), pick or create a project
   and open **Google Auth Platform** (older consoles: APIs & Services, OAuth consent screen).
2. **Branding:** give the app a name and a support email.
3. **Audience:** user type External, publishing status **Testing**, then add each person's
   Google address under **Test users**. While the app is in Testing, only those addresses can
   sign in. This list is how you let people in or take them out.
4. **Clients:** create a client of type **Web application** with the authorized redirect URI
   `http://localhost:3000/api/auth/callback/google`.
5. Copy `.env.example` to `.env.local` and paste the client ID and secret into
   `AUTH_GOOGLE_ID` and `AUTH_GOOGLE_SECRET`. Restart `npm run dev`.

Things to know:

- **Keep the Google app in Testing**, or set `FIRSTPAYCHECK_ALLOWED_EMAILS`. Published "In
  production", any Google account could sign in. Each would only ever see their own empty
  workspace, but they would be using your app.
- **Open the app at `http://localhost:3000`**, the address registered with Google, not
  `127.0.0.1:3000`.
- **Sessions last 12 hours** and live in a sealed, HTTP-only cookie. Nothing about who signed
  in is stored on disk; the API files each person's data under an id made from their Google
  account number, not their name or email.
- **Other people on their own computers cannot reach `localhost`.** To let them in, the app has
  to run at an HTTPS address they can open: set `NEXTAUTH_URL` to it, list its host in
  `FIRSTPAYCHECK_APP_HOSTS`, and register `<address>/api/auth/callback/google` with Google.
  Their documents then live on that machine, which changes the "stays on our own machines"
  promise in the proposal; decide that as a team first.

## How it reaches the API

The browser never calls the API. It calls `/api/...` on this app's own server
(`src/app/api/[...path]/route.ts`), which checks the request, checks who is signed in, adds
the API token and that person's id, and passes the request on to `http://127.0.0.1:8000`. The
token is read on the server from `../data/api_token`, which the API writes when it first
starts, so there is nothing to configure and nothing secret in the browser.

That server only passes on a request that (`src/lib/proxy-guard.ts`):

- has a Host of `localhost` or `127.0.0.1`,
- carries the `X-FirstPaycheck-App` header the app adds, which a page on another site cannot,
- comes from this same origin, as the browser reports it,
- is one of the routes the app uses, with the method it uses (`/docs` is not one of them), and
- comes from a signed-in account, when Google sign-in is set up.

`npm run dev` and `npm start` listen on `127.0.0.1` only. Keep it that way unless sign-in is set
up; the server refuses to pass requests on under another host name without it.

| Setting (server side, `.env.local`) | What it does |
|---|---|
| `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET` | Turn on Google sign-in. |
| `FIRSTPAYCHECK_ALLOWED_EMAILS` | Optional second gate: addresses and `@domain` entries, comma-separated. |
| `AUTH_SECRET` | The key that seals sessions. Left out, a random one is kept in `../data/session_secret`. |
| `NEXTAUTH_URL` | The app's address, if not `http://localhost:3000`. |
| `FIRSTPAYCHECK_APP_HOSTS` | Host names to accept instead of localhost. Needs sign-in. |
| `FIRSTPAYCHECK_API_URL` | Where the API is, if not `http://127.0.0.1:8000`. |
| `FIRSTPAYCHECK_DATA_DIR` | The folder holding `api_token`, if not `../data`. Match the API's. |
| `FIRSTPAYCHECK_API_TOKEN` | Use this token instead of the file. Set it for the API too. |

## Debug log

Set `FIRSTPAYCHECK_DEBUG=1` in `app/.env.local` and each request through the proxy leaves a line in
`../data/debug.log` and in this terminal: the route, the status, how long it took, and why when the
proxy answered it itself (refused by the guard, not signed in, API off). No bodies, headers or
queries. The API writes the rest to the same file; `api/README.md`, "Debug log", has the levels.

## No dead ends

Whenever a screen says something is missing, disagrees or was refused, it offers the way to settle it:

- A card that is waiting names what it waits on and links to the card that holds it: "Set your pay" for salary, pay frequency and start date, "Type it in" for the rest.
- The plan page asks for a missing or disputed pay value itself (`components/dashboard/missing-pay.tsx`).
- Two documents that disagree can be settled by correcting either one, or by setting the value yourself.
- A card whose calculator refused an input keeps the control or a link that changes it (`SectionCard`'s `repair`).

Keep to this when adding a card or a message: say what is needed, and put the way to give it next to it.

## Rules this code keeps

- **No math.** Every figure on a screen is a calculator's output from the API, shown unchanged.
  `src/lib/format.ts` only formats. A figure that changes settles into place; it never counts
  through in-between numbers.
- **No calculator output before confirmation.** A card whose values are not confirmed shows
  what is missing instead of a number.
- **The disclaimer is on every screen**, in the footer, worded once in `safety/disclaimer.json`.
  The estimate note sits under the plan's title, and the chat note under each answer.
- **Nothing in browser storage.** No `localStorage` or `sessionStorage`, with or without
  sign-in. Document text and the profile live on the server; the page keeps responses in memory.
- **Charts** use the fixed series colours in `src/app/globals.css` (`--chart-1` to `--chart-5`),
  always beside a table or list that gives the same values.

## Look and feel

Plain on purpose. One place sets the look: the tokens at the top of `src/app/globals.css`. A
cool off-white page, white cards on soft shadows, deep navy text, and a single flat indigo
accent for the next thing to do. No gradients on text or fills, no decorative icons.

Words are used only where they do a job:

- A screen has a title. It gets a line of help only if you could not use it without one.
- No eyebrow labels, taglines or sentences that restate the title or the navigation.
- A card shows its numbers. Its footnotes sit behind a "Notes" toggle; anything that changes
  a decision (a warning, the stock plan's holding period) stays in view.
- Buttons say one or two words: Start, Next, Confirm, Select.
- The disclaimer appears once per screen, in the footer.

Interaction habits worth keeping when adding screens:

- Changes show at once and save behind them (confirming a value, ticking the checklist,
  moving a slider), and go back if saving fails.
- Every slider has a box for typing the exact number. Dragging and the arrow keys move in
  ordinary steps, Shift locks onto bigger round numbers, Ctrl onto finer ones, and marks jump
  straight to the amounts that matter (full match, the limit). Money leads; the percent sits
  beside it.
- One primary action per screen, bottom right or in a sticky bar.
- Every screen starts with `PageHeader`; loading states are skeletons the shape of the content.
- Anything destructive asks first.

## Where things are

    src/app/api/            the server-side door to the API (adds the token), sign-in routes
    src/proxy.ts            sends signed-out visitors to /signin, when sign-in is set up
    src/lib/auth.ts         server only: Google sign-in and the current user
    src/lib/auth-rules.ts   who may sign in, where they land after; tests/ covers it
    src/lib/proxy-guard.ts  which requests the door lets through; tests/ covers it
    src/lib/api-token.ts    server only: reads the API token
    src/lib/api.ts          the browser's API client and the stub fallback
    src/lib/hooks.ts        one data hook per API path
    src/lib/format.ts       how money, dates and field names are written
    src/lib/types.ts        the API's shapes
    src/components/         the shell, page header, page links, chat panel, dashboard cards
    src/components/ui/      shadcn/ui components (generated; add more with `npx shadcn add`)
    public/stubs/           generated by `python -m api.make_stubs`; don't edit by hand
