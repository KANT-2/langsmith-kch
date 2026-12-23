import assert from "node:assert/strict";
import test from "node:test";
import { cardsOf, moodOf, nextAsks, noticeHref, readTrail } from "./chat-cards.ts";
const amount = { pass_id: "a", label: "A", settled: false, unused_value: 1, remaining_installment_principal: 2, next_billing_on: null };
test("묻는 말에 맞는 카드만, 해결된 이용권의 금액은 뺀다", () => {
  const data = { amounts: [amount, { ...amount, settled: true }], passes: [{ pass_id: "a" }] };
  assert.equal(cardsOf({ intent: "money", data }).amounts.length, 1); assert.equal(cardsOf({ intent: "money", data }).passes.length, 0);
  assert.equal(cardsOf({ intent: "briefing", data }).passes.length, 0); assert.deepEqual(cardsOf({ intent: "passes" }).passes, []);
  assert.equal(cardsOf({ intent: "cases", data: { cases: [{ decision: "SILENT" }, { decision: "HOLD" }] } }).cases.length, 1);
});
test("한 사람을 물으면 그 사람 약속만", () => {
  const loans = [{ counterparty_ref: "친구 B", status: "completed" }, { counterparty_ref: "동생", status: "active" }];
  assert.equal(cardsOf({ intent: "loans", reply: "친구 B에게 받을 돈은 다 받았어요.", data: { loans } }).loans.length, 0);
  assert.equal(cardsOf({ intent: "loans", reply: "받을 돈은 1건이에요.", data: { loans } }).loans.length, 1);
});
test("실제로 읽은 것만 말한다", () => {
  assert.equal(readTrail({ intent: "x", tool_calls: [{ tool: "passes", ok: true, count: 4 }, { tool: "loans", ok: false, count: 2 }, { tool: "goals", ok: true, count: 0 }] }), "이용권 4개를 살펴봤어요");
  assert.equal(readTrail({ intent: "unknown" }), "");
});
test("상태: 오류·생각·막힘·확인·결과·빈 답을 나눈다", () => {
  assert.equal(moodOf(undefined, "x"), "error"); assert.equal(moodOf(undefined), "think"); assert.equal(moodOf({ intent: "blocked_send", blocked: {} }), "hold"); assert.equal(moodOf({ intent: "unknown" }), "check");
  assert.equal(moodOf({ intent: "money", data: { amounts: [amount] } }), "result"); assert.equal(moodOf({ intent: "goals", tool_calls: [{ tool: "goals", ok: true, count: 0 }] }), "empty"); assert.equal(moodOf({ intent: "passes", tool_calls: [{ tool: "passes", ok: true, count: 1 }] }), "speak");
  assert.equal(nextAsks("money").length, 2); assert.equal(nextAsks(undefined).length, 2);
});
test("할부를 물으면 이용권 3개까지, 다른 돈 질문은 2개까지", () => {
  const amounts = [amount, amount, amount, amount];
  assert.equal(cardsOf({ intent: "money", data: { amounts, amounts_about: "installment" } }).amounts.length, 3);
  assert.equal(cardsOf({ intent: "money", data: { amounts } }).amounts.length, 2);
});
test("폐업 소식을 말하면 소식 넣기로 이어 준다", () => {
  assert.equal(noticeHref({ intent: "unknown", data: { next_step: { kind: "add_notice", pass_id: "a b" } } }), "/notices/new?pass=a%20b");
  assert.equal(noticeHref({ intent: "unknown", data: { next_step: { kind: "add_notice", pass_id: null } } }), "/notices/new");
  assert.equal(noticeHref({ intent: "unknown", data: {} }), null);
});
