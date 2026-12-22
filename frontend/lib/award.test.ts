import test from "node:test";
import assert from "node:assert/strict";
import {
  calendarSourceLabel,
  changedFieldsLabel,
  confidencePct,
  dDayLabel,
  defenseRequirementLabel,
  evidenceFieldLabel,
  evidenceKindLabel,
  evidenceStatusLabel,
  evidenceStatusTone,
  feasibilitySummary,
  preventionChangedFieldsLabel,
  preventionRiskLabel,
  preventionRiskTone,
  replyConfirmMessage,
  replyTrustLabel,
  replyTrustTone,
  slotsToAvailability,
  weeklyToSlots,
  deadlineStatusLabel,
  deadlineStatusTone,
  icsFileName,
  installmentPrecheckLabel,
  monthValue,
  replyStatusLabel,
  replyStatusTone,
  reportPdfName,
  scopeStatusLabel,
  wonKrw,
} from "./award.ts";

test("deadline labels: unknown stays 미확인 and never becomes a guessed date", () => {
  assert.equal(deadlineStatusLabel("unconfirmed"), "미확인");
  assert.equal(deadlineStatusLabel("today"), "오늘");
  assert.equal(deadlineStatusLabel("unknown_status"), "unknown_status");
  assert.equal(dDayLabel(null), "미확인");
  assert.equal(dDayLabel(0), "D-0 (오늘)");
  assert.equal(dDayLabel(5), "D-5");
  assert.equal(dDayLabel(-3), "3일 지남");
  assert.equal(deadlineStatusTone("passed"), "coral");
  assert.equal(deadlineStatusTone("due_soon"), "amber");
  assert.equal(deadlineStatusTone("upcoming"), "forest");
  assert.equal(deadlineStatusTone("unconfirmed"), "line");
});

test("reply statuses distinguish no reply / partial / rejected / deadline change", () => {
  assert.equal(replyStatusLabel("no_reply"), "답변 없음");
  assert.equal(replyStatusLabel("partial_accept"), "부분 수락");
  assert.equal(replyStatusLabel("rejected"), "거절");
  assert.equal(replyStatusLabel("deadline_changed"), "기한 변경");
  assert.equal(replyStatusTone("rejected"), "coral");
  assert.equal(replyStatusTone("partial_accept"), "forest");
  assert.equal(replyStatusTone("no_reply"), "line");
});

test("conditional 18-20 scope labels say what is and is not provided", () => {
  assert.equal(scopeStatusLabel("read_only_review_available"), "읽기 전용 검토만 제공");
  assert.equal(scopeStatusLabel("not_implemented_until_real_data"), "실데이터 확보 전 미구현");
  assert.equal(scopeStatusLabel("blocked_until_consent_policy"), "동의·권한 정책 전 차단");
  assert.match(calendarSourceLabel("stub_not_real"), /실제 일정 아님/);
  assert.match(calendarSourceLabel("not_connected"), /미연결/);
  assert.match(installmentPrecheckLabel("possible_if_service_not_provided"), /카드사 심사/);
});

test("money and file names follow the server value exactly", () => {
  assert.equal(wonKrw(1920000), "1,920,000원");
  assert.equal(wonKrw(null), "미확인");
  assert.equal(wonKrw(0), "0원");
  assert.equal(reportPdfName("2026-12"), "떼돈-결과리포트-202612.pdf");
  assert.equal(icsFileName("pass-a", "pass_expiry", "2027-01-10"), "pass-a-pass_expiry-2027-01-10.ics");
});

test("monthValue uses KST month even near the UTC month boundary", () => {
  // 2026-12-31T16:00:00Z = 2027-01-01 01:00 KST
  assert.equal(monthValue(new Date("2026-12-31T16:00:00Z")), "2027-01");
  assert.equal(monthValue(new Date("2026-12-31T14:59:00Z")), "2026-12");
});

test("evidence labels keep server status and confidence as given", () => {
  assert.equal(evidenceStatusLabel("linked"), "연결됨");
  assert.equal(evidenceStatusLabel("needs_confirmation"), "확인 필요");
  assert.equal(evidenceStatusTone("linked"), "forest");
  assert.equal(evidenceStatusTone("needs_confirmation"), "amber");
  assert.equal(evidenceKindLabel("receipt"), "영수증");
  assert.equal(evidenceFieldLabel("business_name"), "업체명");
  assert.equal(confidencePct(0.85), "85%");
  assert.equal(confidencePct(null), "확인 못 함");
});

test("prevention plan labels translate only server field names and severities", () => {
  assert.equal(preventionRiskLabel("expiry_unused"), "만료 위험");
  assert.equal(preventionRiskTone("high"), "coral");
  assert.equal(preventionRiskTone("info"), "amber");
  assert.equal(preventionRiskTone("none"), "line");
  assert.equal(preventionChangedFieldsLabel(["expires_on", "next_billing_on"]), "만료일, 다음 청구일");
  assert.equal(defenseRequirementLabel("met"), "충족");
  assert.equal(defenseRequirementLabel("unknown"), "확인 필요");
});

test("weekly availability round-trips between stored pairs and seven weekday inputs", () => {
  assert.deepEqual(weeklyToSlots([[0, 2.0], [3, 1.0]]), [2, 0, 0, 1, 0, 0, 0]);
  assert.deepEqual(weeklyToSlots(undefined), [0, 0, 0, 0, 0, 0, 0]);
  assert.deepEqual(slotsToAvailability([2, 0, 0, 1, 0, 0, 0]), [
    { weekday: 0, slots: 2 },
    { weekday: 3, slots: 1 },
  ]);
  assert.deepEqual(slotsToAvailability([0, 0, 0, 0, 0, 0, 0]), []);
  assert.equal(changedFieldsLabel(["availability"]), "가용 시간");
});

test("feasibility summary uses server numbers and never invents a calculation", () => {
  assert.equal(feasibilitySummary({ computed: false, reason: "가용 시간이 확인되지 않아 계산하지 않아요" }), "가용 시간이 확인되지 않아 계산하지 않아요");
  assert.match(feasibilitySummary({ computed: true, possible_to_exhaust: true, available_slots: 12, remaining_sessions: 10 }), /12회.*10회/);
  assert.match(feasibilitySummary({ computed: true, possible_to_exhaust: false, available_slots: 4, remaining_sessions: 10, shortfall: 6 }), /6회 부족/);
  assert.equal(feasibilitySummary(null), "가용 시간을 저장하면 계산해요");
});

test("reply trust badge separates flagged pasted replies from confirmable replies", () => {
  assert.equal(replyTrustLabel("flagged", false), "출처 미확인");
  assert.equal(replyTrustTone("flagged", false), "coral");
  assert.equal(replyTrustLabel("needs_confirmation", true), "확인 대기");
  assert.equal(replyTrustTone("needs_confirmation", true), "amber");
  assert.equal(replyTrustLabel("confirmed", true), "확인됨");
  assert.equal(replyTrustTone("confirmed", true), "forest");
  assert.match(replyConfirmMessage({ relation: "partial_agreed", settlement: { promised_amount: 300000, final_settlement: false } }), /300,000원/);
  assert.match(replyConfirmMessage({ relation: "deadline_changed", new_expected_refund_on: "2027-01-10" }), /2027년 1월 10일/);
  assert.match(replyConfirmMessage({ relation: "rejected" }), /바뀌지 않아요/);
});
