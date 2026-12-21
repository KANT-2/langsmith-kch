import test from "node:test";
import assert from "node:assert/strict";
import { targetHref, untilLabel } from "./notify.ts";

test("routes every notification target to its own screen", () => {
  assert.equal(targetHref({ type: "case", case_id: "c 1", pass_id: "p" }), "/cases/c%201");
  assert.equal(targetHref({ type: "loan", loan_id: "l1", case_id: "x" }), "/loans/l1");
  assert.equal(targetHref({ type: "refund", case_id: "c2", pass_id: "p" }), "/cases/c2/refund");
  assert.equal(targetHref({ type: "pass", pass_id: "pass-a" }), "/passes/pass-a");
  assert.equal(targetHref({ type: "weekly" }), null);
  assert.equal(untilLabel("2026-12-28T09:00:00+09:00"), "12월 28일까지");
  assert.equal(untilLabel("nope"), "");
});
