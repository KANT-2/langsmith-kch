import test from "node:test";
import assert from "node:assert/strict";
import { emptyForm, fieldLabel, formErrors, fromDraft, toPayload } from "./pass-form.ts";

test("an OCR draft fills the form and empty fields stay empty", () => {
  const f = fromDraft({ business: { name: "B필라테스", branch: "망원점" }, contract: { product_name: "30회 이용권", total_sessions: 30, price: 1500000, signed_on: "2026-11-01" }, payment: { method: "card_lump_sum", amount: 1500000, paid_on: "2026-11-01" } });
  assert.equal(f.name, "B필라테스");
  assert.equal(f.sessions, "30");
  assert.equal(f.expiresOn, "");
  assert.deepEqual(formErrors(f), {});
  assert.equal(fieldLabel("contract.price"), "계약 금액");
});

test("required fields and installment rules are checked before saving", () => {
  const e = formErrors(emptyForm());
  assert.ok(e.name && e.product && e.signedOn && e.method && e.amount && e.paidOn);
  const f = { ...emptyForm(), name: "A", product: "10회", signedOn: "2026-12-01", method: "card_installment" as const, amount: "600,000", paidOn: "2026-12-01", months: "6", paidCount: "7" };
  assert.equal(formErrors(f).paidCount, "낸 회차가 할부 개월 수보다 많아요.");
  assert.equal(formErrors({ ...f, months: "1" }).months, "할부 개월 수는 2개월 이상이에요.");
  assert.equal(formErrors({ ...f, sessions: "10", used: "11", paidCount: "2" }).used, "쓴 횟수가 총 횟수보다 많아요.");
});

test("payload is nested, strips commas, and clears installment when not card installment", () => {
  const f = { ...emptyForm(), name: " A필라테스 ", product: "40회", sessions: "40", price: "2,400,000", signedOn: "2026-09-20", method: "card_lump_sum" as const, amount: "2,400,000", paidOn: "2026-09-20", months: "6" };
  const p = toPayload(f);
  assert.equal(p.business?.name, "A필라테스");
  assert.equal(p.business?.branch, null);
  assert.equal(p.contract?.price, 2400000);
  assert.equal(p.payment?.installment, null);
  assert.equal(p.contract?.expires_on, null);
  const inst = toPayload({ ...f, method: "card_installment", paidCount: "2", nextBilling: "2026-12-25" });
  assert.deepEqual(inst.payment?.installment, { months: 6, paid_count: 2, next_billing_on: "2026-12-25" });
});

test("maps intake missing_fields to form keys", async () => {
  const { missingKeys } = await import("./pass-form.ts");
  assert.deepEqual(missingKeys(["contract.price", "payment.paid_on", "unknown"]), ["price", "paidOn"]);
});

test("정수가 아닌 횟수는 다른 값으로 바꾸지 않고 다시 적게 한다", () => {
  const f = { ...emptyForm(), name: "A", product: "20회", signedOn: "2026-12-01", method: "cash" as const, amount: "600,000", paidOn: "2026-12-01", sessions: "50" };
  for (const used of ["2.5", "-2", "두번"]) assert.ok(formErrors({ ...f, used }).used, used);
  for (const sessions of ["-10", "1.5e3"]) assert.ok(formErrors({ ...f, sessions }).sessions, sessions);
  const ok = { ...f, used: "５회" };
  assert.deepEqual(formErrors(ok), {});
  assert.equal(toPayload(ok).usage?.used_sessions, 5);
});
