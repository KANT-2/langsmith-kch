import { test } from "node:test";
import assert from "node:assert/strict";
import { canApprove, invalidatePending, holdTitle, isPending, moneyLabel, missingLabel } from "./presentation.ts";
import type { Draft } from "./types.ts";
test("unknown money stays distinct from zero; amounts are not combined", () => {
  assert.equal(moneyLabel(null), "확인 필요"); assert.equal(moneyLabel(undefined), "확인 필요");
  assert.equal(moneyLabel(0), "0원"); assert.equal(moneyLabel(1920000), "192만 원");
  assert.equal(moneyLabel(1600000), "160만 원");
});
test("only pending drafts can be acted on", () => {
  assert.equal(isPending({ status: "pending_approval" } as Draft), true);
  for (const status of ["approved", "mock_sent", "rejected", "invalidated", "superseded"]) assert.equal(isPending({ status } as Draft), false);
  assert.equal(missingLabel("usage.used_sessions"), "현재까지 이용한 횟수");
});

test("writer failure explains why approval is unavailable", () => {
  assert.match(holdTitle(["execution_failed"]), /승인하거나 보낼 수 없어요/);
  assert.equal(holdTitle([]), "확인할 자료가 더 필요해요.");
});
test("a correction invalidates every pending route and preserves past decisions", () => {
  const rows = ["pending_approval", "pending_approval", "mock_sent", "rejected"].map(status => ({ status } as Draft));
  assert.deepEqual(invalidatePending(rows).map(d => d.status), ["invalidated", "invalidated", "mock_sent", "rejected"]);
});
test("approval requires a pending draft with citations and no missing information", () => {
  const ready = { status: "pending_approval", citations: [{}] } as Draft;
  assert.ok(canApprove(ready));
  assert.ok(!canApprove({ ...ready, citations: [] }));
  assert.ok(!canApprove({ ...ready, missing_info: ["usage.used_sessions"] }));
  assert.ok(!canApprove({ ...ready, status: "invalidated" }));
});
