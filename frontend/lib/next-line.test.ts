import test from "node:test";
import assert from "node:assert/strict";
import { factsFrom, nextLine, sameTopic, type NextFacts } from "./next-line.ts";
const all: NextFacts = { action: true, installment: true, pass: true, borrower: "동기" };
const said = (...intents: string[]) => intents.map((intent) => ({ reply: { intent } }));

test("대화에 이어지는 말을 권하고 이미 물은 것은 다시 권하지 않는다", () => {
  assert.equal(nextLine([], all), "요청서 준비됐어?");
  assert.equal(nextLine(said("cases"), all), "그럼 남은 할부는 얼마야?");
  assert.equal(nextLine(said("cases", "money"), all), "동기 언제 갚기로 했지?");
  assert.equal(nextLine(said("cases", "money", "loans"), all), "이용권 몇 번 남았어?");
  assert.equal(nextLine(said("cases", "money", "loans", "passes", "notifications"), all), null);
});
test("자료가 없으면 그 말은 권하지 않는다", () => {
  assert.equal(nextLine([], { ...all, action: false, borrower: null }), "남은 할부 얼마야?");
  assert.equal(nextLine([], { action: false, installment: false, pass: false, borrower: null }), null);
  assert.equal(nextLine([], null), null);
  assert.equal(nextLine([], { ...all, action: false, borrower: "고등학교 동창 모임" }), "빌려준 돈은 언제 받아?");
});
test("답하지 못했거나 오류가 난 뒤에도 답할 수 있는 말을 권한다", () => {
  assert.equal(nextLine(said("unknown"), all), "그럼 요청서는 준비됐어?");
  assert.equal(nextLine([{}], all), "그럼 요청서는 준비됐어?");
});
test("위 버튼과 같은 이야기를 겹쳐 권하지 않는다", () => {
  assert.equal(sameTopic("요청서 준비됐어?", "그럼 요청서는 준비됐어?"), true);
  assert.equal(sameTopic("얼마 돌려받아?", "그럼 안 쓴 수업은 얼마어치야?"), true);
  assert.equal(sameTopic("맡긴 일 있어?", "그럼 요청서는 준비됐어?"), false);
  assert.equal(sameTopic("새 알림 있어?", null), false);
});
const pass = (pass_id: string, left = 0) => ({ pass_id, payment: left ? { method: "card_installment", amount: 1, installment: { months: 6, paid_count: 6 - left } } : { method: "card_lump_sum", amount: 1 } }) as never;
const act = (case_id: string, pass_id: string) => ({ case_id, pass_id, decision: "ACTION" }) as never;
test("할부가 없는 이용권으로 답할 상황이면 할부 대신 안 쓴 수업을 권한다", () => {
  const passes = [pass("pilates", 4), pass("swim")];
  assert.equal(factsFrom(passes, [], []).installment, true);
  assert.equal(factsFrom(passes, [act("c1", "pilates")], []).installment, true);
  const swim = factsFrom(passes, [act("c1", "swim")], []);
  assert.equal(swim.installment, false);
  assert.equal(nextLine(said("cases"), swim), "그럼 안 쓴 수업은 얼마어치야?");
  assert.equal(factsFrom(passes, [act("c1", "pilates"), act("c2", "swim")], []).installment, false);
  assert.equal(factsFrom(passes, [], [], "swim").installment, false);
  assert.equal(factsFrom([], [], []).installment, false);
});
