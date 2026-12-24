import assert from "node:assert/strict";
import { test } from "node:test";
import type { RefundCheck } from "./api.ts";
import { passAlert } from "./pass-alert.ts";
import type { Case, Pass } from "./types.ts";

const T = "2026-12-23";
const pass = (patch: object = {}) => ({ pass_id: "p", resolutions: [], ...patch }) as unknown as Pass;
const kase = (id: string, patch: object = {}) => ({ case_id: id, pass_id: "p", decision: "ACTION", supersedes_case_id: null, classification: { notice_type: "closure" }, ...patch }) as unknown as Case;
const check = (id: string, patch: object = {}) => ({ case_id: id, pass_id: "p", status: "waiting", expected_refund_on: "2026-12-29", checked_event_id: null, snooze_until: null, received_amount: null, ...patch }) as unknown as RefundCheck;
const label = (r: RefundCheck) => { const a = passAlert(pass(), [kase("c")], [r], T); return a?.kind === "closure" ? a.label : a?.kind; };

test("환불을 다 받은 이용권은 완료로 간다", () => {
  const got = check("c", { status: "received", received_amount: 540000 });
  assert.deepEqual(passAlert(pass(), [kase("c")], [got], T), { kind: "refunded", check: got });
  const settled = pass({ resolutions: [{ kind: "refund_received", settles_all: true }] });
  assert.deepEqual(passAlert(settled, [kase("c")], [], T), { kind: "refunded", check: null });
});

test("일부만 받은 기록은 끝난 것이 아니다", () => {
  const p = pass({ resolutions: [{ kind: "refund_received", settles_all: false }] });
  assert.equal(passAlert(p, [kase("c")], [check("c", { received_amount: 400000 })], T)?.kind, "closure");
});

test("환불 상태를 쉬운 말로 알린다", () => {
  assert.deepEqual(passAlert(pass(), [kase("c")], [check("c")], T), { kind: "closure", tone: "amber", label: "환불 기다리는 중", refundOn: "12월 29일 환불 예정" });
  assert.equal(label(check("c", { expected_refund_on: T })), "환불 기다리는 중");
  assert.equal(label(check("c", { expected_refund_on: "2026-12-22" })), "환불 확인 필요");
  assert.equal(label(check("c", { status: "later", snooze_until: "2026-12-25" })), "환불 기다리는 중");
  assert.equal(label(check("c", { status: "later", snooze_until: T })), "환불 확인 필요");
  assert.equal(label(check("c", { status: "partial" })), "환불 일부 받음");
  assert.equal(label(check("c", { status: "not_received" })), "환불 못 받음");
});

test("환불 날짜를 모르거나 환불 기록을 못 읽으면 운영 종료로 남는다", () => {
  assert.deepEqual(passAlert(pass(), [kase("c")], [], T), { kind: "closure", tone: "coral", label: "운영 종료", refundOn: null });
});

test("정정으로 대체된 폐업은 남지 않는다", () => {
  const fixed = kase("n", { supersedes_case_id: "c", decision: "SILENT", classification: { notice_type: "transfer" } });
  assert.equal(passAlert(pass(), [kase("c"), fixed], [check("c", { status: "superseded" })], T), undefined);
});

test("확인 안 된 폐업 소식은 보류이고, 환불이 끝났어도 보류가 있으면 챙긴다", () => {
  const hold = kase("h", { decision: "HOLD" });
  assert.deepEqual(passAlert(pass(), [hold], [], T), { kind: "hold" });
  assert.deepEqual(passAlert(pass(), [kase("c"), hold], [check("c", { status: "received" })], T), { kind: "hold" });
});

test("다른 이용권의 사건은 섞이지 않는다", () => {
  assert.equal(passAlert(pass(), [kase("c", { pass_id: "q" })], [check("c", { pass_id: "q" })], T), undefined);
});
