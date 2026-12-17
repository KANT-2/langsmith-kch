// S17 환불 후속 추적: 상태 → 화면 단계 · 문구 규칙 · 연습용 대역 서버 흐름.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { findBannedWords } from "./copy.ts";
import { fixtureServer, resetFixtures } from "./refund-fixtures.ts";
import {
  HOLD_REASON, PHASE_CHIP, parseWon, primaryAction, refundForCase, refundHeadline, refundPhase, refundTimeline,
  todayRefund, todayRefundCopy, type Refund,
} from "./refunds.ts";

beforeEach(() => resetFixtures());
const get = (id: string) => fixtureServer.get(id);

test("each fixture maps to its screen state", () => {
  const expected: { [id: string]: string } = {
    "rf-candidate": "candidate", "rf-hold-date": "candidate", "rf-hold-amount": "candidate", "rf-hold-request": "candidate",
    "rf-scheduled": "scheduled", "rf-awaiting": "awaiting", "rf-no-response": "no_response", "rf-partial": "partial",
    "rf-completed": "completed", "rf-corrected": "scheduled",
  };
  for (const r of fixtureServer.list()) assert.equal(refundPhase(r), expected[r.refund_id], r.refund_id);
});

test("completed only when the server says so, never from the sum on screen", () => {
  const r: Refund = { ...get("rf-partial"), confirmed_received: 1920000, remaining: 0 };
  assert.notEqual(refundPhase(r), "completed");
  assert.equal(refundPhase(get("rf-completed")), "completed");
  assert.equal(primaryAction(get("rf-completed")), null);
});

test("timeline has five steps and says its state in words", () => {
  for (const r of fixtureServer.list()) {
    const points = refundTimeline(r);
    assert.equal(points.length, 5);
    for (const p of points) assert.ok(p.date && p.label, r.refund_id);
  }
  const awaiting = refundTimeline(get("rf-awaiting"));
  assert.equal(awaiting[3].label, "업체가 안내한 날짜 · 지남");
  assert.equal(awaiting[4].label, "수령 여부 확인 필요");
  assert.equal(refundTimeline(get("rf-candidate"))[3].label, "예정일 후보 · 확인 전");
  assert.equal(refundTimeline(get("rf-hold-request"))[1].label, "실제 요청 확인 필요");
  assert.equal(refundTimeline(get("rf-completed"))[4].label, "수령 완료");
});

test("copy: no banned words, no guarantee or auto-send claims, dates named as the business's", () => {
  const forbidden = ["보장", "확정", "자동으로 보내", "자동 발송", "보내 드릴게요", "돌려받을 수 있어요"];
  const texts: string[] = [...Object.values(PHASE_CHIP).map((c) => c.label), ...Object.values(HOLD_REASON) as string[]];
  for (const r of fixtureServer.list()) {
    const h = refundHeadline(r);
    texts.push(h.title, h.lead, todayRefundCopy(r), primaryAction(r)?.label ?? "", ...refundTimeline(r).map((p) => p.label));
  }
  for (const t of texts) {
    assert.deepEqual(findBannedWords(t), [], t);
    for (const w of forbidden) assert.ok(!t.includes(w), `${w} in ${t}`);
  }
  assert.match(refundHeadline(get("rf-scheduled")).lead, /업체가 안내한 날짜/);
  assert.match(refundHeadline(get("rf-awaiting")).lead, /수령 여부를 확인해 주세요/);
  assert.match(refundHeadline(get("rf-no-response")).lead, /다시 알리지 않아요/);
});

test("N6 confirm registers the promise; old versions are rejected", () => {
  const r = get("rf-candidate");
  assert.throws(() => fixtureServer.confirm(r.refund_id, { terms_version: 9, request_confirmed: true, due_on: "2026-12-25", amount: null, remind_on_due: true }), { status: 409 });
  const next = fixtureServer.confirm(r.refund_id, { terms_version: 1, request_confirmed: true, due_on: "2026-12-25", amount: null, remind_on_due: true });
  assert.equal(refundPhase(next), "scheduled");
  assert.equal(next.due_basis, "relative_resolved");
  assert.equal(next.amount, null);
  const off = fixtureServer.confirm("rf-hold-date", { terms_version: 1, request_confirmed: true, due_on: "2026-12-30", amount: 1920000, remind_on_due: false });
  assert.equal(off.due_basis, "explicit_date");
  assert.match(refundHeadline(off).lead, /알림을 꺼 두셨어요/);
});

test("A13 receipts: evidence-less receipts are not counted; partial then full completes", () => {
  const noProof = fixtureServer.receipts("rf-awaiting", { receipt_version: 0, amount: 500000, on: "2026-12-26", kind: "partial", evidence_name: null });
  assert.equal(noProof.confirmed_received, 0);
  assert.equal(noProof.status, "active");
  assert.ok(noProof.reasons.includes("receipt_unverified"));
  assert.equal(refundHeadline(noProof).title, "받은 기록을 남겼어요");

  const unknown = fixtureServer.receipts("rf-scheduled", { receipt_version: 0, amount: 1920000, on: "2026-12-19", kind: "full", evidence_name: "입금.png" });
  assert.equal(unknown.status, "active", "amount unknown never completes");
  assert.ok(unknown.reasons.includes("amount_unknown"));

  const full = fixtureServer.receipts("rf-partial", { receipt_version: 1, amount: 920000, on: "2026-12-26", kind: "full", evidence_name: "입금.pdf" });
  assert.equal(full.status, "completed");
  assert.equal(full.remaining, 0);
  assert.throws(() => fixtureServer.receipts("rf-partial", { receipt_version: 1, amount: 1, on: "2026-12-26", kind: "partial", evidence_name: "x" }), { status: 409 });
});

test("H9 answers: not yet keeps waiting; due change keeps the old date struck", () => {
  const notYet = fixtureServer.answer("rf-awaiting", { terms_version: 1, answer: "not_yet" });
  assert.equal(refundPhase(notYet), "awaiting");
  assert.equal(refundHeadline(notYet).title, "아직 받지 못했다고 기록했어요");
  assert.equal(primaryAction(notYet)?.step, "receipt");

  const changed = fixtureServer.answer("rf-awaiting", { terms_version: 1, answer: "due_changed", new_due_on: "2026-12-31", reply_body: "31일까지 입금됩니다." });
  assert.equal(changed.terms_version, 2);
  assert.equal(changed.terms_history[0].due_on, "2026-12-25");
  assert.equal(changed.due_on, "2026-12-31");
  assert.equal(refundPhase(changed), "scheduled");
  assert.equal(changed.replies.at(-1)?.corrects_reply_id, "reply-a-1218");
});

test("home picks the one refund that needs a hand; H4d finds the case's refund", () => {
  const list = fixtureServer.list();
  assert.equal(todayRefund(list)?.refund_id, "rf-awaiting");
  assert.equal(todayRefund(list.filter((r) => refundPhase(r) === "completed")), null);
  assert.equal(refundForCase(list, "case-s01-a")?.origin_case_id, "case-s01-a");
  assert.equal(refundForCase([get("rf-scheduled")], "other-case", "pass-a")?.refund_id, "rf-scheduled");
  assert.equal(refundForCase([get("rf-completed")], "other-case", "pass-a"), null);
});

test("parseWon reads plain and 만-unit amounts only", () => {
  assert.equal(parseWon("1,920,000"), 1920000);
  assert.equal(parseWon("192만"), 1920000);
  assert.equal(parseWon("920000원"), 920000);
  assert.equal(parseWon(""), null);
  assert.equal(parseWon("0"), null);
  assert.equal(parseWon("약 백만"), null);
});
