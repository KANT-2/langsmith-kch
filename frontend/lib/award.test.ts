import test from "node:test";
import assert from "node:assert/strict";
import {
  calendarSourceLabel,
  dDayLabel,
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
