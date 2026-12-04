// Starting and ending a Google session from the browser.
//
// Plain form posts to the sign-in routes, rather than the sign-in library's browser helper:
// that helper keeps a marker in localStorage, and this app keeps nothing in browser storage.
// The session itself is a sealed, HTTP-only cookie that scripts cannot read.

async function post(path: string, callbackUrl: string) {
  // The sign-in routes refuse a post without this token, which only a page on this site can fetch.
  const { csrfToken } = await (await fetch("/api/auth/csrf")).json();
  const form = document.createElement("form");
  form.method = "POST";
  form.action = path;
  for (const [name, value] of Object.entries({ csrfToken, callbackUrl })) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    form.appendChild(input);
  }
  document.body.appendChild(form);
  form.submit();
}

/** Go to Google, and come back to `returnTo` (a path on this site) once signed in. */
export const signInWithGoogle = (returnTo: string) => post("/api/auth/signin/google", returnTo);

export const signOut = () => post("/api/auth/signout", "/signin");
