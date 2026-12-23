import assert from "node:assert/strict";
import test from "node:test";
import { dayCell, moneyEvents, shortWon, whenLabel, type MoneyEvent } from "./money-calendar.ts";
import type { LoanView } from "./api.ts";
import type { CalEntry } from "./refund-calendar.ts";
import type { Pass } from "./types.ts";

const D = "2026-12-25";
const pass = (id: string, patch: object = {}) => ({ pass_id: id, business: { name: "온유필라테스" }, contract: { expires_on: null }, payment: { installment: { months: 6, paid_count: 2, next_billing_on: D } }, resolutions: [], ...patch }) as unknown as Pass;
const loan = (patch: object = {}, balance: number | null = 700000) => ({ balance, loan: { loan_id: "l1", role: "lender", counterparty_ref: "친구 B", due_on: D, status: "active", ...patch } }) as unknown as LoanView;
const refund = { key: "c1:scheduled", case_id: "c1", pass_id: "p1", date: D, kind: "scheduled", tone: "ink", label: "환불 확인일", due: 1620000, received: 300000, promised_on: D, resolved: false, carried: true } as CalEntry;
const name = () => "온유필라테스";

test("같은 날 여러 일정이 모이고, 환불 → 차용 → 할부 순서로 선다", () => {
  const e = moneyEvents([refund], [pass("p1"), pass("p2")], [loan()], name);
  assert.deepEqual(e.map((x) => x.kind), ["refund", "loan", "bill", "bill"]);
  assert.equal(e[0].short, "환불 확인일"); assert.equal(e[0].amount, null); assert.equal(e[1].short, "친구 B 70만"); assert.equal(e[2].short, "할부 3회차");
  assert.equal(e[2].title, "온유필라테스 할부 3회차 청구"); assert.equal(e[2].sub, "6개월 할부 · 남은 할부 4회");
});
test("같은 이용권이 두 번 와도 할부 칸은 한 번만", () => {
  assert.equal(moneyEvents([], [pass("p1"), pass("p1")], [], name).filter((x) => x.kind === "bill").length, 1);
});
test("칸에는 2개까지, 3개부터는 나머지를 접는다", () => {
  const list = (n: number) => Array.from({ length: n }, (_, i) => ({ key: String(i) }) as MoneyEvent);
  assert.deepEqual([0, 1, 2, 3, 7].map((n) => { const c = dayCell(list(n)); return [c.show.length, c.more]; }), [[0, 0], [1, 0], [2, 0], [2, 1], [2, 5]]);
});
test("다 냈거나 멈춘 할부, 날짜를 모르는 약속은 올리지 않는다", () => {
  const paid = pass("a", { payment: { installment: { months: 2, paid_count: 2, next_billing_on: null } } });
  const stop = pass("b", { resolutions: [{ kind: "installment_stopped" }] });
  assert.deepEqual(moneyEvents([], [paid, stop, pass("c", { payment: { installment: null } })], [loan({ due_on: null }), loan({ status: "cancelled" })], name), []);
});
test("끝난 약속은 뒤로, 만료일은 있을 때만", () => {
  const e = moneyEvents([], [pass("p", { contract: { expires_on: D } })], [loan({ status: "completed" }, 0)], name);
  assert.deepEqual(e.map((x) => [x.kind, x.done]), [["bill", false], ["expire", false], ["loan", true]]);
});
test("짧은 금액과 남은 날", () => {
  assert.equal(shortWon(1620000), "162만"); assert.equal(shortWon(35000), "3.5만"); assert.equal(shortWon(9900), "9,900");
  assert.deepEqual(["2026-12-22", "2026-12-23", "2026-12-25", "2026-12-20", "2027-01-01"].map((d) => whenLabel(d, "2026-12-22")), ["오늘", "내일", "3일 뒤", "2일 지남", "10일 뒤"]);
});
