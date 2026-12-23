import assert from "node:assert/strict";
import test from "node:test";
import { closingChip, closingOf, closingTitle, todayLine } from "./closing.ts";
const c = (case_id: string, effective_on: string | null, supersedes_case_id: string | null = null, notice_type = "closure") => ({ case_id, supersedes_case_id, classification: { notice_type, effective_on } });
test("종료일이 남았으면 예정, 지났으면 종료, 모르면 단정하지 않는다", () => {
  assert.equal(closingChip({ on: "2026-12-31" }, "2026-12-23"), "12월 31일 종료 예정");
  assert.equal(closingChip({ on: "2026-12-31" }, "2026-12-31"), "오늘 종료");
  assert.equal(closingChip({ on: "2026-12-31" }, "2027-01-01"), "운영 종료");
  assert.equal(closingChip(null, "2026-12-23"), "소식이 바뀌었어요");
  assert.equal(closingChip({ on: null }, "2026-12-23"), "폐업 공지 받음");
});
test("제목도 날짜에 맞게 말한다", () => {
  assert.equal(closingTitle("온유 필라테스", "2026-12-31", "2026-12-23"), "온유 필라테스가 12월 31일에 문을 닫아요.");
  assert.equal(closingTitle("온유 필라테스", "2026-12-31", "2027-01-02"), "온유 필라테스가 문을 닫았어요.");
  assert.equal(closingTitle("온유 필라테스", null, "2026-12-23"), "온유 필라테스가 문을 닫는다고 해요.");
});
test("중복 공지에 날짜가 없어도 원래 날짜를 쓰고, 정정된 폐업은 뺀다", () => {
  assert.deepEqual(closingOf([c("a", "2026-12-31"), c("dup", null)]), { on: "2026-12-31" });
  assert.equal(closingOf([c("a", "2026-12-31"), c("b", null, "a", "transfer")]), null);
  assert.equal(closingOf([]), null);
});
test("오늘 날짜를 늘 쓰고, 폐업일을 알면 남은 날도 말한다", () => {
  assert.equal(todayLine("2026-12-23"), "오늘 12월 23일");
  assert.equal(todayLine("2026-12-23", { on: null }), "오늘 12월 23일");
  assert.equal(todayLine("2026-12-23", { on: "2026-12-31" }), "오늘 12월 23일 · 문 닫기까지 8일 남았어요");
  assert.equal(todayLine("2026-12-31", { on: "2026-12-31" }), "오늘 12월 31일 · 오늘 문을 닫아요");
  assert.equal(todayLine("2027-01-02", { on: "2026-12-31" }), "오늘 1월 2일 · 문 닫은 지 2일 지났어요");
});
