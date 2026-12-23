import assert from "node:assert/strict";
import { test } from "node:test";
import { nextSteps } from "./next-steps.ts";
import type { TodayItem } from "./today.ts";

const item = (key: string, href: string) => ({ key, href, title: key, action: "보기" }) as TodayItem;
const refund = item("refund-1", "/cases/1/refund"), draft = item("case-2", "/cases/2"), loan = item("/loans/b", "/loans/b");
const all = [refund, draft, loan];
const keys = (x: TodayItem[]) => x.map((i) => i.key);

test("이야기와 맞는 일을 먼저, 나머지는 급한 순서로 두 개까지", () => {
  assert.deepEqual(keys(nextSteps({ intent: "loans" }, all)), ["/loans/b", "refund-1"]);
  assert.deepEqual(keys(nextSteps({ intent: "briefing" }, all)), ["refund-1", "case-2"]);
  assert.deepEqual(keys(nextSteps({ intent: "money" }, [loan, draft])), ["case-2", "/loans/b"]);
});
test("요청서 답에는 사건 카드의 단추를 되풀이하지 않음", () => {
  assert.deepEqual(keys(nextSteps({ intent: "cases" }, all)), ["refund-1", "/loans/b"]);
});
test("막힌 요청·확인 카드·답 없음·할 일 없음이면 권하지 않음", () => {
  assert.equal(nextSteps({ intent: "blocked_send", blocked: {} }, all).length, 0);
  assert.equal(nextSteps({ intent: "action_confirm", pending_confirmation: {} }, all).length, 0);
  assert.equal(nextSteps(undefined, all).length, 0); assert.equal(nextSteps({ intent: "money" }, []).length, 0);
});
