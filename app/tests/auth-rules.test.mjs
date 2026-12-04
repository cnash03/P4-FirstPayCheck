// Who may sign in and where they land afterwards: run with `npm test`.
import assert from "node:assert/strict";
import { test } from "node:test";

import { emailAllowed, googleUserId, isGoogleUserId, safeReturnPath } from "../src/lib/auth-rules.ts";

test("with no list, anyone Google lets through may sign in", () => {
  assert.equal(emailAllowed("new.hire@example.com", undefined), true);
  assert.equal(emailAllowed("new.hire@example.com", "  "), true);
  assert.equal(emailAllowed(null, undefined), false);
  assert.equal(emailAllowed("", undefined), false);
});

test("with a list, only its addresses and domains may sign in", () => {
  const list = "ana@example.com, @team.example.org ,Ben@Example.com";
  for (const email of ["ana@example.com", "ANA@example.com", "ben@example.com", "anyone@team.example.org"]) {
    assert.equal(emailAllowed(email, list), true, email);
  }
  for (const email of ["carl@example.com", "ana@example.com.evil.test", "x@notteam.example.org", "team.example.org", null]) {
    assert.equal(emailAllowed(email, list), false, String(email));
  }
});

test("a Google account id becomes a plain folder-safe id", () => {
  assert.equal(googleUserId("108204268033311374519"), "google-108204268033311374519");
  assert.equal(isGoogleUserId("google-108204268033311374519"), true);
  for (const bad of ["local", "google-", "google-12a", "google-1/../2", "108204268033311374519", undefined, 7, ""]) {
    assert.equal(isGoogleUserId(bad), false, String(bad));
  }
});

test("after signing in you land on this site only", () => {
  assert.equal(safeReturnPath("/dashboard"), "/dashboard");
  assert.equal(safeReturnPath("/documents?x=1"), "/documents?x=1");
  for (const bad of [null, "", "https://evil.example", "//evil.example", "/\\evil.example", "dashboard", "/signin", "/signin?from=/x"]) {
    assert.equal(safeReturnPath(bad), "/", String(bad));
  }
});
