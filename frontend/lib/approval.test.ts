import test from "node:test";
import assert from "node:assert/strict";
import { compareDrafts, deadlineText, expiresAt, looksExpired } from "./approval.ts";
import type { Draft } from "./types.ts";

const base = { draft_id: "a", body: "1,920,000원의 환급을 요청드립니다.", title: "환급 요청", created_at: "2026-12-22T10:00:00+09:00",
  citations: [{ citation_id: "c", source_id: "s", article: "제16조", quote: "원문" }] } as unknown as Draft;

test("expiry runs from verified_at, and from created_at when it is missing or null", () => {
  const noon = Date.parse("2026-12-23T12:00:00+09:00");
  assert.equal(looksExpired(base, noon), true);
  assert.equal(looksExpired({ ...base, verified_at: null }, noon), true);
  assert.equal(looksExpired({ ...base, verified_at: "2026-12-22T13:00:00+09:00" }, noon), false);
  // 본문만 고친 새 버전: created_at은 새것이어도 검증 시각이 옛것이면 만료예요
  assert.equal(looksExpired({ created_at: "2026-12-23T11:59:00+09:00", verified_at: "2026-12-22T10:00:00+09:00" }, noon), true);
  assert.equal(looksExpired(base, expiresAt(base)! - 1), false);
  assert.equal(looksExpired(base, expiresAt(base)!), true);
});

test("deadline is shown in Seoul time and a broken date is not guessed", () => {
  assert.match(deadlineText({ created_at: "2026-12-22T01:26:00Z" }), /12월 23일/);
  assert.equal(deadlineText({ created_at: "" }), "");
  assert.equal(looksExpired({ created_at: "" }), false);
});

test("compareDrafts separates amount, evidence and wording", () => {
  assert.equal(compareDrafts(base, { ...base, draft_id: "b" }).same, true);
  const m = compareDrafts(base, { ...base, body: "1,800,000원의 환급을 요청드립니다." });
  assert.deepEqual([m.money.same, m.evidence.same, m.body.same], [false, true, false]);
  assert.deepEqual([m.money.was, m.money.now], [["1,920,000원"], ["1,800,000원"]]);
  const e = compareDrafts(base, { ...base, citations: [] });
  assert.deepEqual([e.money.same, e.evidence.same, e.same], [true, false, false]);
});
