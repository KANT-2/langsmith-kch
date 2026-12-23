import assert from "node:assert/strict";
import { test } from "node:test";
import { forecast, lastUsableDay, neededPerWeek, weeksLeft } from "./usage-forecast.ts";

test("예상 사용은 남은 횟수·기간 안 이용·예약 가능 중 가장 작은 값", () => {
  assert.deepEqual(forecast(32, 8, 2), { weeks: 8, expected: 16, left: 16, enough: false });
  assert.equal(forecast(32, 8, 4).enough, true);
  assert.equal(forecast(32, 8, 7).expected, 32);
  assert.equal(forecast(32, 8, 4, 10).expected, 10);
});
test("다 쓰려면 주 몇 번", () => { assert.equal(neededPerWeek(32, 8), 4); assert.equal(neededPerWeek(100, 2), null); assert.equal(neededPerWeek(0, 2), 0); });
test("만료일이 없으면 예측하지 않고, 지난 날짜는 0주", () => {
  assert.equal(weeksLeft(null, "2026-12-22"), null); assert.equal(weeksLeft("2026-12-01", "2026-12-22"), 0); assert.equal(weeksLeft("2027-02-16", "2026-12-22"), 8);
});
test("문 닫는 날이 만료일보다 빠르면 그날까지로 계산한다", () => {
  const end = lastUsableDay("2027-10-04", "2026-12-31");
  assert.deepEqual(end, { on: "2026-12-31", closing: true });
  const f = forecast(32, weeksLeft(end.on, "2026-12-23")!, 2);
  assert.equal(f.expected, 2); assert.equal(f.left, 30); assert.equal(f.enough, false);
  assert.equal(neededPerWeek(32, weeksLeft(end.on, "2026-12-23")!), null);
  assert.deepEqual(lastUsableDay("2026-12-25", "2026-12-31"), { on: "2026-12-25", closing: false });
  assert.deepEqual(lastUsableDay(null, null), { on: null, closing: false });
});
