import assert from "node:assert/strict";
import { test } from "node:test";
import { passTag } from "./today.ts";
import type { Pass } from "./types.ts";

const mk = (id: string, who: string, method: string, months?: number, branch = "연남점") => ({
  pass_id: id, member: { member_id: id, display_name: who }, business: { name: "A필라테스", branch },
  contract: { product_name: "40회 이용권", signed_on: "2026-09-20" },
  payment: { method, installment: months ? { months, paid_count: 2, next_billing_on: null } : null },
}) as unknown as Pass;

test("같은 가게 이용권이 한 장이면 구분 글자를 붙이지 않는다", () => {
  const a = mk("a", "사용자 A", "card_installment", 6), m = mk("m", "사용자 A", "bank_transfer", undefined, "망원점");
  assert.equal(passTag(a, [a, m]), "");
});

test("같은 가게 이용권이 여러 장이면 다른 점(누구 것·결제 방법)으로 구분한다", () => {
  const all = [mk("a", "사용자 A", "card_installment", 6), mk("b", "사용자 B", "card_installment", 2), mk("c", "사용자 C", "bank_transfer")];
  assert.deepEqual(all.map((p) => passTag(p, all)), ["사용자 A · 카드 6개월 할부", "사용자 B · 카드 2개월 할부", "사용자 C · 계좌이체"]);
});

test("내 이용권끼리는 이름 대신 결제 방법, 그것도 같으면 계약일로 구분한다", () => {
  const x = mk("x", "나", "card_installment", 6), y = mk("y", "나", "bank_transfer");
  assert.equal(passTag(x, [x, y]), "카드 6개월 할부");
  const z = mk("z", "나", "card_installment", 6);
  assert.equal(passTag(x, [x, z]), "9월 20일 계약");
});

test("다음 확인: 같은 날 할 일이 여럿이면 '외 N건', 같은 가게면 누구 것인지 붙인다", async () => {
  const { nextCheck } = await import("./today.ts");
  const a = mk("a", "사용자 A", "card_installment", 6), d = mk("d", "사용자 D", "card_installment", 6);
  const week = [
    { title: "A필라테스 연남점 할부 3회차 청구", date: "2026-12-25", pass_id: "a" },
    { title: "A필라테스 연남점 할부 3회차 청구", date: "2026-12-25", pass_id: "d" },
  ];
  const got = nextCheck({ loans: [], refunds: [], week, today: "2026-12-22", passes: [a, d] });
  assert.deepEqual(got, { date: "2026-12-25", what: "A필라테스 연남점 할부 3회차 청구 (사용자 A) 외 1건" });
});
