import assert from "node:assert/strict";
import test from "node:test";
import { passCta } from "./pass-cta.ts";
const c = (case_id: string, decision: string, notice_type = "closure") => ({ case_id, decision, classification: { notice_type } });
test("폐업했고 수업이 남았으면 남은 횟수로 급하게 말한다", () => {
  assert.deepEqual(passCta([c("a", "ACTION")], true, 32), { caseId: "a", label: "남은 32회, 날리기 전에 확인하기" });
  assert.equal(passCta([c("a", "ACTION")], true, null)?.label, "문 닫기 전에 꼭 확인하기");
});
test("같은 공지를 다시 받아도 할 일이 있는 폐업 사건을 연다", () => {
  assert.equal(passCta([c("a", "ACTION"), c("dup", "SILENT")], true, 32)?.caseId, "a");
});
test("다 썼거나 정정됐으면 겁주지 않는다", () => {
  assert.deepEqual(passCta([c("a", "SILENT")], true, 0), { caseId: "a", label: "센터 소식 확인하기" });
  assert.deepEqual(passCta([c("b", "ACTION", "succession")], true, 32), { caseId: "b", label: "센터 소식 확인하기" });
});
test("보류는 자료를 묻고, 소식이 없으면 버튼이 없다", () => {
  assert.equal(passCta([c("h", "HOLD", "other")], false, 32)?.label, "필요한 자료 보기");
  assert.equal(passCta([], false, 32), null);
  assert.equal(passCta([c("s", "SILENT", "other")], false, 32), null);
});
