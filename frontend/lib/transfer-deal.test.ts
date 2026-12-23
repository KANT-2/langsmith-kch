import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError } from "./api.ts";
import { dealError, dealSteps, totalLine, type Deal } from "./transfer-deal.ts";

const deal = (over: Partial<Deal> = {}): Deal => ({
  deal_id: "trd-1", version: 1, role: "buyer", title: "A필라테스", pass_id: null, listing_id: "tl-01", demo_listing: true,
  terms: { price: 900000, fee: 50000, fee_payer: "buyer", remaining_sessions: 18, expires_on: "2027-03-31", handover_on: "2027-01-05", center_consent: true },
  terms_version: 2, agreed: { me: 2, other: 2 }, checks: { paid_amount: 0, registered_on: null, usable_on: null },
  status: "AGREED", status_label: "", closed: null,
  money: { buyer_total: 950000, seller_net: 900000, paid_amount: 0, unpaid_amount: 900000, price_per_session: 50000 },
  missing_terms: [], changed_since_agreed: [], warnings: [], note: "", created_at: "", ...over,
});
const states = (d: Deal) => dealSteps(d).map((s) => s.state).join(" ");

test("지난 조건에 한 동의는 끝난 것으로 치지 않는다", () => {
  assert.equal(states(deal({ agreed: { me: 1, other: 1 } })), "mine next next next next");
  assert.equal(states(deal()), "done mine next next next");
});

test("명의가 먼저 바뀌어도 입금을 끝난 것으로 보지 않는다", () => {
  const d = deal({ checks: { paid_amount: 400000, registered_on: "2026-12-23", usable_on: null } });
  assert.equal(states(d), "done mine done next next");
  assert.equal(dealSteps(d)[1].detail, "400,000원 / 900,000원");
});

test("그만둔 기록에는 다음 할 일이 없다", () => {
  assert.ok(!states(deal({ status: "CANCELLED", closed: { status: "CANCELLED", reason: "changed_mind", at: "" } })).includes("mine"));
});

test("역할에 맞는 금액을 보여 주고 모르면 계산하지 않는다", () => {
  assert.equal(totalLine(deal()), "95만 원");
  assert.equal(totalLine(deal({ role: "seller" })), "90만 원");
  assert.equal(totalLine(deal({ money: { ...deal().money, buyer_total: null } })), "수수료를 정하면 계산해요");
});

test("서버가 알려 준 이유를 그대로 보여 주고 형식 오류는 공통 안내로 바꾼다", () => {
  assert.equal(dealError(new ApiError(422, { error: "fee_over_price", detail: "수수료가 거래 금액보다 커요." })), "수수료가 거래 금액보다 커요.");
  assert.equal(dealError(new ApiError(422, { detail: [{ loc: ["body"] }] })), "입력한 값을 다시 확인해 주세요.");
});
