import { test } from "node:test";
import assert from "node:assert/strict";
import { amountOf, dateProblem, longDate, parseTyped, withCommas } from "./fields.ts";

test("직접 입력한 날짜를 여러 형식으로 읽는다", () => {
  assert.equal(parseTyped("2027.01.25"), "2027-01-25");
  assert.equal(parseTyped("2027-1-5"), "2027-01-05");
  assert.equal(parseTyped("20270125"), "2027-01-25");
  assert.equal(parseTyped("2027년 1월 25일"), "2027-01-25");
  assert.equal(parseTyped("1.25", "2026-12-22"), "2026-01-25");
});
test("없는 날짜는 받지 않는다", () => {
  assert.equal(parseTyped("2027.02.30"), null);
  assert.equal(parseTyped("2026.13.01"), null);
  assert.equal(parseTyped("abc"), null);
});
test("범위 밖이면 이유를 말한다", () => {
  assert.equal(dateProblem("2027-01-25", "2027-01-01", "2027-12-31"), "");
  assert.match(dateProblem("2026-12-31", "2027-01-01"), /부터 고를 수 있어요/);
  assert.match(dateProblem("2028-01-01", undefined, "2027-12-31"), /까지 고를 수 있어요/);
});
test("요일까지 붙여 보여 준다", () => {
  assert.equal(longDate("2027-01-25"), "2027년 1월 25일 (월)");
  assert.equal(longDate("2026-12-22"), "2026년 12월 22일 (화)");
});
test("금액: 빈칸은 모름(null), 0원과 다르다", () => {
  assert.equal(amountOf(""), null);
  assert.equal(amountOf("0"), 0);
  assert.equal(amountOf("1,600,000"), 1600000);
  assert.equal(withCommas("1600000"), "1,600,000");
  assert.equal(withCommas(""), "");
});

test("금액 칸: '만'을 원으로 바꾸고, 소수는 다른 금액으로 바꾸지 않는다", async () => {
  const { typedWon } = await import("./fields.ts");
  assert.equal(typedWon("50만원"), "500000"); assert.equal(typedWon("240만"), "2400000"); assert.equal(typedWon("1.5만원"), "15000");
  assert.equal(typedWon("3만 5000원"), "35000"); assert.equal(typedWon("１２０"), "120"); assert.equal(typedWon("1,500,000"), "1500000");
  assert.equal(typedWon("007"), "7"); assert.equal(typedWon(""), ""); assert.equal(typedWon("1.5"), null); assert.equal(typedWon("1."), null);
  assert.equal(typedWon("50만5000"), "505000"); assert.equal(typedWon("50만5천원"), "505000"); assert.equal(typedWon("5천"), null); assert.equal(typedWon("1억"), null);
});
