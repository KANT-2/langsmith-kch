import { test } from "node:test";
import assert from "node:assert/strict";
import { changeConditions } from "./decision-change.ts";

test("hold reasons map to the one fact that would change the decision", () => {
  assert.deepEqual(changeConditions(["missing_notice_source"]), ["센터 공식 앱·홈페이지·문자 원문처럼 출처가 확인되는 공지가 오면 다시 판단해요."]);
  assert.equal(changeConditions(["unknown_code"]).length, 0);
  assert.equal(changeConditions(undefined).length, 0);
});

test("no legal guarantee wording", () => {
  for (const s of changeConditions(["missing_notice_source", "citation_not_verified", "impact_unknown"])) {
    assert.doesNotMatch(s, /보장|반드시 환불|받을 수 있어요/);
  }
});
