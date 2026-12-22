import test from "node:test";
import assert from "node:assert/strict";
import { kindLabel, scopeLabel, shortDate, splitMemories } from "./memory.ts";
import type { Memory } from "./api.ts";
import type { Pass } from "./types.ts";

const m = (id: string, active: boolean, updated: string, extra: Partial<Memory> = {}) =>
  ({ memory_id: id, active_for_judgment: active, updated_at: updated, scope: "global", pass_id: null, kind: "fact", ...extra } as Memory);

test("only confirmed memories go to the judgment list, newest first", () => {
  const { active, pending } = splitMemories([m("a", false, "2026-12-01T00:00:00+09:00"), m("b", true, "2026-12-02T00:00:00+09:00"), m("c", true, "2026-12-03T00:00:00+09:00")]);
  assert.deepEqual(active.map((x) => x.memory_id), ["c", "b"]);
  assert.deepEqual(pending.map((x) => x.memory_id), ["a"]);
});

test("labels kinds and scopes in Korean", () => {
  assert.equal(kindLabel("goal"), "이용 목표");
  assert.equal(kindLabel("something-new"), "기억");
  const passes = [{ pass_id: "pass-a", business: { business_id: "b", name: "A필라테스", branch: "연남점" } }] as Pass[];
  assert.equal(scopeLabel({ scope: "global", pass_id: null }, passes), "전체 약속");
  assert.equal(scopeLabel({ scope: "pass", pass_id: "pass-a" }, passes), "A필라테스 연남점");
  assert.equal(scopeLabel({ scope: "pass", pass_id: "gone" }, passes), "지금 없는 이용권");
  assert.equal(shortDate("2026-12-21T11:48:50+09:00"), "12/21");
  assert.equal(shortDate(null), "");
});
