// 화면 문구 규칙 테스트. 실행: npm test (Node 22 내장 테스트, 추가 설치 없음)
import { test } from "node:test";
import assert from "node:assert/strict";
import { findBannedWords, formatDate, formatMoney } from "./copy.ts";

test("formatMoney: 만 원 단위와 경계값", () => {
  assert.equal(formatMoney(1920000), "192만 원");
  assert.equal(formatMoney(1600000), "160만 원");
  assert.equal(formatMoney(1234567), "1,234,567원");
  assert.equal(formatMoney(0), "0원");
  assert.equal(formatMoney(-50000), "-5만 원");
  assert.equal(formatMoney(Number.NaN), "-");
});

test("formatDate: 시간대와 상관없이 날짜만", () => {
  assert.equal(formatDate("2026-12-25"), "12월 25일");
  assert.equal(formatDate("2026-01-05T23:30:00+09:00"), "1월 5일");
});

test("findBannedWords: 금지어를 찾는다", () => {
  assert.deepEqual(findBannedWords("에이전트가 환불 보장을 해 드려요"), ["에이전트", "환불 보장"]);
  assert.deepEqual(findBannedWords("판정: HOLD"), ["HOLD"]);
});

test("findBannedWords: 정상 표현은 걸리지 않는다", () => {
  assert.deepEqual(findBannedWords("가상계좌로 결제했습니다"), []);
  assert.deepEqual(findBannedWords("STORAGE 용량과 THRESHOLD 값"), []);
  assert.deepEqual(findBannedWords("모의 보낸 편지함에 저장돼요"), []);
  assert.deepEqual(findBannedWords("체험 수업", ["체험 수업"]), []);
});

test("friendlyDates: 올해는 연도 없이, 다른 해는 연도까지", async () => {
  const { friendlyDates } = await import("./copy.ts");
  assert.equal(friendlyDates("기한은 2027-01-25이에요.", 2026), "기한은 2027년 1월 25일이에요.");
  assert.equal(friendlyDates("다음 확인 2026-12-21", 2026), "다음 확인 12월 21일");
});
