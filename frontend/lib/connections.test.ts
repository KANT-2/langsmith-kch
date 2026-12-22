import { test } from "node:test";
import assert from "node:assert/strict";
import { capabilityRows, connectHref, lawLine } from "./connections.ts";

test("granted only for scopes actually consented", () => {
  const rows = capabilityRows(["https://www.googleapis.com/auth/calendar.readonly"], true);
  assert.deepEqual(rows.map((r) => [r.capability, r.granted]), [["gmail", false], ["calendar", true], ["drive", false]]);
  assert.ok(capabilityRows(["https://www.googleapis.com/auth/calendar.readonly"], false).every((r) => !r.granted));
});

test("every capability states what it never does", () => {
  for (const r of capabilityRows([], false)) assert.match(r.never, /않아요/);
});

test("connect link asks one capability", () => {
  assert.equal(connectHref("http://a", "drive"), "http://a/api/connectors/google/connect?capability=drive");
});

test("law line is honest about fallback", () => {
  assert.match(lawLine({ configured: false, priority_laws: [], corpus_laws: ["민법", "이자제한법"] }), /사본 2개/);
  assert.match(lawLine(null), /못했어요/);
});
