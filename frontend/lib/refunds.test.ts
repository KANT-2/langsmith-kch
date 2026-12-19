// S17 환불 후속 추적: 상태 → 화면 단계 · 문구 규칙 · 연습용 대역 서버 흐름.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { findBannedWords } from "./copy.ts";
import { fixtureServer, resetFixtures } from "./refund-fixtures.ts";
import {
  HOLD_REASON, PHASE_CHIP, parseWon, primaryAction, refundForCase, refundHeadline, refundPhase, refundTimeline,
  todayRefund, todayRefundCopy, toRefund, type Outcome, type Refund, type RefundView,
} from "./refunds.ts";

beforeEach(() => resetFixtures());
const model = (v: RefundView) => toRefund(v, fixtureServer.context(v.refund.refund_id));
const get = (id: string) => model(fixtureServer.get(id));
const all = () => fixtureServer.list().map(model);
const out = (o: Outcome) => model(o.refund);

test("each fixture maps to its screen state", () => {
  const expected: { [id: string]: string } = {
    "rf-candidate": "candidate", "rf-hold-date": "candidate", "rf-hold-amount": "candidate", "rf-hold-request": "candidate",
    "rf-scheduled": "scheduled", "rf-awaiting": "awaiting", "rf-no-response": "no_response", "rf-partial": "partial",
    "rf-completed": "completed", "rf-corrected": "scheduled", "rf-pending-terms": "scheduled",
  };
  for (const r of all()) assert.equal(refundPhase(r), expected[r.refund_id], r.refund_id);
});

test("completed only when the server says so, never from the sum on screen", () => {
  const r: Refund = { ...get("rf-partial"), confirmed_received: 1920000, remaining: 0 };
  assert.notEqual(refundPhase(r), "completed");
  assert.equal(refundPhase(get("rf-completed")), "completed");
  assert.equal(primaryAction(get("rf-completed")), null);
});

test("timeline has five steps and says its state in words", () => {
  for (const r of all()) {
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
  for (const r of all()) {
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

test("N6 confirm registers the promise; old versions are rejected with stale_terms", () => {
  assert.throws(() => fixtureServer.confirm("rf-candidate", { expected_terms_version: 9, request_confirmed: true, due_on: "2026-12-25" }), { status: 409, code: "stale_terms" });
  const next = toRefund(fixtureServer.confirm("rf-candidate", { expected_terms_version: 1, request_confirmed: true, due_on: "2026-12-25", reminder_enabled: true }));
  assert.equal(refundPhase(next), "scheduled");
  assert.equal(next.due_basis, "relative_resolved", "same date keeps its basis");
  assert.equal(next.amount, null);
  const off = toRefund(fixtureServer.confirm("rf-hold-date", { expected_terms_version: 1, request_confirmed: true, due_on: "2026-12-30", amount: 1920000, reminder_enabled: false }));
  assert.equal(off.due_basis, "explicit_date");
  assert.equal(off.remind_on_due, false);
  assert.match(refundHeadline(off).lead, /알림을 꺼 두셨어요/);
  assert.throws(() => fixtureServer.confirm("rf-hold-request", { expected_terms_version: 1, due_on: "2026-12-25" }), { code: "request_unconfirmed" });
  assert.throws(() => fixtureServer.confirm("rf-scheduled", { expected_terms_version: 1, due_on: "2026-12-30" }), { code: "invalid_override" });
});

test("A13 receipts: no evidence is not counted; same receipt_id with evidence upgrades; full completes", () => {
  const noProof = out(fixtureServer.receipts("rf-awaiting", { receipt_id: "r1", amount: 500000, on: "2026-12-26" }));
  assert.equal(noProof.confirmed_received, 0);
  assert.ok(noProof.reasons.includes("receipt_unverified"));
  assert.equal(refundHeadline(noProof).title, "받은 기록을 남겼어요");
  const upgraded = out(fixtureServer.receipts("rf-awaiting", { receipt_id: "r1", amount: 500000, on: "2026-12-26", evidence_ref: "a.png", evidence_hash: "h1" }));
  assert.equal(upgraded.receipts.length, 1);
  assert.equal(upgraded.confirmed_received, 500000);
  assert.throws(() => fixtureServer.receipts("rf-awaiting", { receipt_id: "r1", amount: 1, on: "2026-12-26", evidence_ref: "a.png", evidence_hash: "h1" }), { code: "receipt_conflict" });
  const dup = fixtureServer.receipts("rf-awaiting", { receipt_id: "r2", amount: 500000, on: "2026-12-26", evidence_ref: "a.png", evidence_hash: "h1" });
  assert.deepEqual(dup.reasons, ["duplicate_event"]);

  const unknown = out(fixtureServer.receipts("rf-scheduled", { receipt_id: "r3", amount: 1920000, on: "2026-12-19", evidence_ref: "x.png", evidence_hash: "h3" }));
  assert.equal(unknown.status, "active", "amount unknown never completes");
  assert.ok(unknown.reasons.includes("amount_unknown"));

  const full = out(fixtureServer.receipts("rf-partial", { receipt_id: "r4", amount: 1020000, on: "2026-12-26", evidence_ref: "y.pdf", evidence_hash: "h4" }));
  assert.equal(full.status, "completed");
  assert.equal(full.remaining, 0);
});

test("H9 answers: not_received drafts a follow-up; due_changed keeps the old date struck", () => {
  const notYet = out(fixtureServer.answer("rf-awaiting", { expected_terms_version: 1, answer: "not_received" }));
  assert.equal(refundPhase(notYet), "awaiting");
  assert.equal(refundHeadline(notYet).title, "아직 받지 못했다고 기록했어요");
  assert.equal(primaryAction(notYet)?.step, "receipt");
  assert.equal(notYet.followups.filter((f) => f.status === "pending_approval").length, 1);

  const changed = out(fixtureServer.answer("rf-awaiting", { expected_terms_version: 1, answer: "due_changed", new_due_on: "2026-12-31" }));
  assert.equal(changed.terms_version, 2);
  assert.equal(changed.terms_history[0].due_on, "2026-12-25");
  assert.equal(changed.due_on, "2026-12-31");
  assert.equal(refundPhase(changed), "scheduled");
  assert.equal(changed.followups[0].status, "invalidated", "old-terms draft is not used");
});

test("business correction waits in pending_terms until the user confirms", () => {
  const r = get("rf-pending-terms");
  assert.equal(r.due_on, "2026-12-25");
  assert.equal(primaryAction(r)?.step, "terms");
  const next = toRefund(fixtureServer.confirm("rf-pending-terms", { expected_terms_version: 1 }));
  assert.equal(next.due_on, "2027-01-08");
  assert.equal(next.terms_version, 2);
  assert.equal(next.pending_terms, null);
  assert.equal(next.terms_history[0].due_on, "2026-12-25");
});

test("toRefund reads the server's RefundView as is", () => {
  const view: RefundView = {
    refund: { refund_id: "rf-1", owner_id: "guest-x", origin_case_id: "case-s01", pass_id: "pass_a", counterparty_ref: "biz_a",
      request_confirmed: true, amount: 1920000, due_on: "2026-12-25", due_basis: "relative_resolved", terms_version: 1,
      receipt_version: 0, status: "active", receipts: [], source_refs: ["rp-1"] },
    confirmed_received: 0, remaining: 1920000, pending_terms: null, followups: [],
    latest_case: { case_id: "c1", event_id: "e1", refund_id: "rf-1", decision: "ACTION", reasons: ["receipt_check_due"], summary: "s",
      checklist: [], artifact_ids: [], supersedes_case_id: null, created_at: "2026-12-25T15:30:00Z" },
    replies: [{ reply_id: "rp-1", message_date: "2026-12-18", reply_text: "다음 주 금요일까지 환불해 드리겠습니다.", due_quote: "다음 주 금요일까지",
      amount_quote: null, corrects_reply_id: null, received_at: "2026-12-18T01:00:00Z",
      conversation_context: { amount_scope: "partial", agreed_total: 1920000, due_on: "2026-12-30",
        payment_status: "received", request_status: "requested" } }],
    terms_history: [], reminder_enabled: null, last_asked_at: null, unused_value: 1920000, request_confirmed_at: "2026-12-16T03:00:00Z",
  };
  const r = toRefund(view, { business_name: "A필라테스 연남점", request_drafted_on: "2026-12-15T02:00:00Z" });
  assert.equal(r.as_of, "2026-12-26", "case time is read as a Seoul date");
  assert.equal(r.remind_on_due, true, "null reminder means we still ask");
  assert.equal(r.replies[0].body, view.replies![0].reply_text);
  assert.deepEqual(r.replies[0].conversation_context, view.replies![0].conversation_context);
  assert.equal(r.confirmed_received, 0, "받았다는 답변만으로 입금이 확정되지 않는다");
  assert.equal(r.request_confirmed_on, "2026-12-16");
  assert.equal(r.request_drafted_on, "2026-12-15");
  assert.equal(refundPhase(r), "awaiting");
  assert.equal(r.candidate, null);
  const bare = toRefund({ ...view, latest_case: null, reminder_enabled: false });
  assert.equal(bare.business_name, "업체");
  assert.equal(bare.remind_on_due, false);
  assert.deepEqual(bare.reasons, []);
});

test("home picks the one refund that needs a hand; H4d finds the case's refund", () => {
  const list = all();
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
