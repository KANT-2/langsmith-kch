import assert from "node:assert/strict";
import { test } from "node:test";
import { forecast, neededPerWeek, weeksLeft } from "./usage-forecast.ts";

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
