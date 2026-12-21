import test from "node:test";
import assert from "node:assert/strict";
import { pace } from "./pass-validity.ts";

test("no expiry → nothing to say", () => {
  assert.equal(pace(null, 10, "2026-12-21"), null);
});

test("pace per week and tone", () => {
  const easy = pace("2027-03-15", 5, "2026-12-21")!; // 84일, 주 0.42회
  assert.equal(easy.tone, "forest");
  assert.match(easy.sub, /주 0\.5회꼴/);
  const tight = pace("2027-01-20", 10, "2026-12-21")!; // 30일, 주 2.33회
  assert.equal(tight.tone, "amber");
  assert.equal(tight.title, "30일 남음 · 남은 10회");
  const hard = pace("2026-12-31", 8, "2026-12-21")!; // 10일, 주 5.6회
  assert.equal(hard.tone, "coral");
  assert.match(hard.sub, /연장·정지 규정/);
});

test("expired with sessions left asks about carry-over", () => {
  const p = pace("2026-12-01", 3, "2026-12-21")!;
  assert.equal(p.tone, "coral");
  assert.ok(p.days < 0);
  assert.match(p.title, /지났어요 · 3회 남음/);
});

test("used up or unknown count", () => {
  assert.equal(pace("2027-01-01", 0, "2026-12-21")!.title, "다 썼어요");
  assert.match(pace("2027-01-01", null, "2026-12-21")!.title, /11일 남음/);
  assert.equal(pace("2026-12-21", 2, "2026-12-21")!.title, "오늘까지 · 남은 2회");
});
