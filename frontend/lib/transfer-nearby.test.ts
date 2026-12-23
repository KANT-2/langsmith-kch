import assert from "node:assert/strict";
import { test } from "node:test";
import { expiryLabel, listingQuery, prefillAnswers, priceLine } from "./transfer-nearby.ts";

test("빈 조건은 주소에 붙이지 않는다", () => {
  assert.equal(listingQuery({}), "");
  assert.equal(listingQuery({ gu: "", side: "" }), "");
  const q = new URLSearchParams(listingQuery({ gu: "마포구", dong: "연남동", category: "필라테스", side: "sell", passId: "pass-a" }).slice(1));
  assert.deepEqual(Object.fromEntries(q), { gu: "마포구", dong: "연남동", category: "필라테스", side: "sell", pass_id: "pass-a" });
});

test("만료까지 남은 날을 짧게 보여 준다", () => {
  assert.equal(expiryLabel(19), "D-19");
  assert.equal(expiryLabel(0), "오늘 만료");
  assert.equal(expiryLabel(-1), "기한 지남");
  assert.equal(expiryLabel(null), "기한 미확인");
});

test("가격과 1회당 가격을 한 줄로 만든다", () => {
  assert.equal(priceLine(900000, 50000, "sell"), "900,000원 · 1회 50,000원");
  assert.equal(priceLine(500000, 50000, "buy"), "예산 500,000원 · 1회 50,000원");
  assert.equal(priceLine(600000, null, "sell"), "600,000원");
  assert.equal(priceLine(null, null, "sell"), "가격 미정");
});

test("양도글 값을 점검 질문의 답으로 바꾼다", () => {
  assert.deepEqual(
    prefillAnswers({ role: "buyer", listing_only: true, text: "(가상 양도글) 18회", remaining_sessions: 18, expires_on: "2027-03-31", biz_reg_no: "000-00-00001" }),
    { role: "buyer", source: "listing", text: "(가상 양도글) 18회", remaining: "18", expiry: "2027-03-31", biz: "0000000001" },
  );
  // 모르는 값은 비워 두고, 잘못된 번호는 넣지 않는다
  assert.deepEqual(
    prefillAnswers({ role: "seller", listing_only: true, text: "", remaining_sessions: null, expires_on: null, biz_reg_no: "123" }),
    { role: "seller", source: "listing" },
  );
});
