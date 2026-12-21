import test from "node:test";
import assert from "node:assert/strict";
import { partialProblem, refundView } from "./refund.ts";
import type { RefundCheck } from "./api.ts";

const base = { case_id: "c", pass_id: "p", expected_refund_on: "2026-12-10", status: "waiting", checked_event_id: null, received_amount: null, remaining_amount: null, snooze_until: null } as unknown as RefundCheck;

test("H9 stages: before due, asking, and the four answers", () => {
  assert.equal(refundView(null).stage, "none");
  assert.equal(refundView(base).stage, "scheduled");
  assert.equal(refundView(base).canAnswer, false);
  const asking = refundView({ ...base, checked_event_id: "e1" });
  assert.equal(asking.stage, "asking");
  assert.ok(asking.canAnswer);
  const got = refundView({ ...base, status: "received", received_amount: 1920000 });
  assert.ok(got.resolved);
  assert.ok(!got.canAnswer && !got.canReplan);
  assert.equal(refundView({ ...base, status: "later", snooze_until: "2026-12-24" }).title, "2026.12.24에 다시 여쭤볼게요");
  assert.ok(refundView({ ...base, status: "not_received" }).canReplan);
});

test("partial refund is never shown as resolved", () => {
  const v = refundView({ ...base, status: "partial", received_amount: 100000, remaining_amount: 1820000 });
  assert.equal(v.resolved, false);
  assert.equal(v.tone, "amber");
  assert.match(v.title, /남은 1,820,000원/);
  assert.ok(v.canAnswer);
});

test("validates a partial amount against the contract amount", () => {
  assert.equal(partialProblem("", 1000), "받은 금액을 적어 주세요.");
  assert.equal(partialProblem("100,000", 1920000), null);
  assert.match(partialProblem("2,000,000", 1920000) ?? "", /클 수 없어요/);
  assert.match(partialProblem("1920000", 1920000) ?? "", /다 받았어요/);
  assert.equal(partialProblem("5000", null), null);
});
