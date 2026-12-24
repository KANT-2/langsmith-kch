import test from "node:test";
import assert from "node:assert/strict";
import { awaitsDueDate, latestSuccessor, partialProblem, refundAmounts, refundView, refundViewFor, replyOptions } from "./refund.ts";
import type { RefundCheck } from "./api.ts";

const base = { case_id: "c", pass_id: "p", expected_refund_on: "2026-12-10", status: "waiting", checked_event_id: null, received_amount: null, remaining_amount: null, snooze_until: null } as unknown as RefundCheck;

test("H9 stages: before due, asking, and the four answers", () => {
  assert.equal(refundView(null).stage, "none");
  assert.equal(refundView(base).stage, "scheduled");
  // 약속한 날 전에도 먼저 들어온 돈은 기록할 수 있어요. '못 받음·나중에'는 그날이 지나야 골라요.
  assert.ok(refundView(base, "2026-12-10").canAnswer);
  assert.equal(refundView(base, "2026-12-10").stage, "scheduled");
  assert.deepEqual(replyOptions(base, "2026-12-10"), ["received", "partial"]);
  // 날짜가 지났으면 '지금 환불 점검하기'를 거쳐 받았는지 물어요.
  assert.equal(refundView(base, "2026-12-11").stage, "overdue");
  assert.deepEqual(replyOptions(base, "2026-12-11"), ["received", "partial", "not_received", "later"]);
  // 예정일 전에 일부만 받은 건은 남은 돈도 그날을 기다려요. 지난 뒤에 답한 건은 기다리지 않아요.
  const early = { ...base, status: "partial", responded_at: "2026-12-08T01:00:00Z" } as RefundCheck;
  assert.deepEqual(replyOptions(early, "2026-12-09"), ["received", "partial"]);
  assert.ok(awaitsDueDate(early));
  assert.ok(!awaitsDueDate({ ...early, responded_at: "2026-12-10T15:30:00Z" }));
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
  assert.match(v.title, /남은 182만 원/);
  assert.ok(v.canAnswer);
});

test("validates a partial amount against the remaining limit", () => {
  assert.equal(partialProblem("", 1000), "받은 금액을 적어 주세요.");
  assert.equal(partialProblem("100,000", 1920000), null);
  assert.match(partialProblem("2,000,000", 1920000) ?? "", /클 수 없어요/);
  assert.match(partialProblem("1920000", 1920000) ?? "", /다 받았어요/);
  // 일부 수령 뒤에는 남은 금액이 상한이에요 (최초 예상액 1,920,000이 아니라 1,120,000)
  assert.match(partialProblem("1,120,001", 1120000) ?? "", /클 수 없어요/);
  assert.match(partialProblem("1120000", 1120000) ?? "", /다 받았어요/);
  assert.equal(partialProblem("300,000", 1120000), null);
  assert.equal(partialProblem("5000", null), null);
});

test("refund amounts only label server values and never add them up (#68 contract)", () => {
  // #68: expected_refund_amount=최초 예상액, received_amount=누적, remaining_amount=최초−누적
  const first = refundAmounts({ ...base, status: "partial", expected_refund_on: "2026-12-18", expected_refund_amount: 1920000, received_amount: 300000, remaining_amount: 1620000,
    history: [{ response: "partial", at: "x", expected_refund_on: "2026-12-18", received_amount: 300000, remaining_amount: 1620000, received_total: 300000, snooze_until: null }] } as RefundCheck);
  assert.deepEqual(first.map((r) => r.key), ["initial", "received", "remaining"]);
  assert.deepEqual(first.map((r) => r.value), [1920000, 300000, 1620000]);
  assert.equal(first[1].label, "지금까지 받은 금액 (합계)");
  // 일부 수령 뒤 새 예정일을 적어도 최초 예상액은 그대로 남아요 (r2: 남은 금액으로 덮어쓰지 않음)
  const again = refundAmounts({ ...base, status: "waiting", expected_refund_on: "2026-12-19", expected_refund_amount: 1920000, received_amount: 300000, remaining_amount: 1620000,
    history: [{ response: "partial", at: "x", expected_refund_on: "2026-12-18", received_amount: 300000, remaining_amount: 1620000, received_total: 300000, snooze_until: null }] } as RefundCheck);
  assert.deepEqual(again.map((r) => [r.key, r.value]), [["initial", 1920000], ["received", 300000], ["remaining", 1620000], ["next_due", "2026.12.19"]]);
  // 두 번째 일부 수령: received_amount는 누적(1,100,000), 남은 금액은 820,000
  const cumulative = refundAmounts({ ...base, status: "partial", expected_refund_on: "2027-01-10", expected_refund_amount: 1920000, received_amount: 1100000, remaining_amount: 820000,
    history: [
      { response: "partial", at: "x", expected_refund_on: "2026-12-18", received_amount: 800000, remaining_amount: 1120000, received_total: 800000, snooze_until: null },
      { response: "partial", at: "y", expected_refund_on: "2027-01-10", received_amount: 300000, remaining_amount: 820000, received_total: 1100000, snooze_until: null },
    ] } as RefundCheck);
  assert.deepEqual(cumulative.map((r) => r.value), [1920000, 1100000, 820000]);
  const fresh = refundAmounts({ ...base, expected_refund_amount: 1920000, history: [] } as unknown as RefundCheck);
  assert.equal(fresh[0].label, "처음 예상한 환불액");
  assert.equal(refundAmounts({ ...base, status: "received", received_amount: 1920000, remaining_amount: 0, history: [] } as unknown as RefundCheck).some((r) => r.key === "remaining"), false);
});

test("a corrected case is shown as superseded even if the server still says partial", () => {
  const cases = [{ case_id: "a" }, { case_id: "b", supersedes_case_id: "a" }, { case_id: "c", supersedes_case_id: "b" }];
  assert.equal(latestSuccessor("a", cases), "c");
  assert.equal(latestSuccessor("c", cases), null);
  const v = refundViewFor({ ...base, status: "partial" } as RefundCheck, "c");
  assert.equal(v.stage, "superseded");
  assert.ok(!v.canAnswer && !v.canReplan);
  assert.equal(refundViewFor({ ...base, status: "partial" } as RefundCheck, null).stage, "partial");
});

test("환불 응답 요청 id는 매번 다르고 서버 길이 제한(8~80자) 안이에요", async () => {
  const { newRequestId } = await import("./refund.ts");
  const a = newRequestId(), b = newRequestId();
  assert.notEqual(a, b);
  for (const x of [a, b]) assert.ok(x.length >= 8 && x.length <= 80);
});

test("지난 예정일은 서버 점검 전까지 응답을 잠그고 정정·수령 상태를 우선한다", () => {
  assert.equal(refundViewFor(base, null, "2026-12-10").stage, "scheduled");
  const due = refundViewFor(base, null, "2026-12-11");
  assert.equal(due.stage, "overdue");
  assert.equal(due.canAnswer, false);
  assert.equal(refundViewFor(base, "new", "2026-12-11").stage, "superseded");
  assert.equal(refundView({ ...base, checked_event_id: "checked" }, "2026-12-11").stage, "asking");
  assert.equal(refundView({ ...base, status: "partial" }, "2026-12-11").stage, "partial");
});
