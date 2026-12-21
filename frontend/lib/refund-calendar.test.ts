import test from "node:test";
import assert from "node:assert/strict";
import { calendarEntries, initialMonth, ledgerSummary, monthGrid, shiftMonth } from "./refund-calendar.ts";
import { refundView } from "./refund.ts";
import type { RefundCheck } from "./api.ts";

const base = { case_id: "c1", pass_id: "p1", expected_refund_on: "2026-12-10", status: "waiting", checked_event_id: null, responded_at: null,
  expected_refund_amount: 600000, received_amount: null, remaining_amount: null, snooze_until: null, history: [] } as unknown as RefundCheck;

test("superseded checks are hidden; received is dimmed on the day it was answered", () => {
  const out = calendarEntries([
    { ...base, case_id: "old", status: "superseded" },
    { ...base, case_id: "done", status: "received", received_amount: 600000, remaining_amount: 0, responded_at: "2026-12-11T16:30:00+00:00" },
  ]);
  assert.equal(out.length, 1);
  assert.equal(out[0].case_id, "done");
  assert.equal(out[0].resolved, true);
  assert.equal(out[0].date, "2026-12-12"); // KST 기준 다음 날
  assert.equal(out[0].due, 0);
});

test("stage per status matches the H9 screen", () => {
  const cases: [Partial<RefundCheck>, string][] = [
    [{}, "scheduled"], [{ checked_event_id: "e1" }, "asking"], [{ status: "not_received" }, "not_received"],
    [{ status: "partial", received_amount: 200000, remaining_amount: 400000 }, "partial"], [{ status: "later", snooze_until: "2026-12-14" }, "later"],
  ];
  for (const [patch, kind] of cases) {
    const c = { ...base, ...patch } as RefundCheck;
    const [e] = calendarEntries([c]);
    assert.equal(e.kind, kind);
    assert.equal(e.resolved, refundView(c).resolved);
  }
});

test("later sits on the re-ask day, not the promised day", () => {
  const [e] = calendarEntries([{ ...base, status: "later", snooze_until: "2026-12-14" }]);
  assert.equal(e.date, "2026-12-14");
  assert.equal(e.promised_on, "2026-12-10");
});

test("partial refund then a new date: remaining amount moves to the new day, old day stays as prior", () => {
  // #68 (PUT refund-plan): 일부 수령 뒤 새 예정일 → status waiting, expected_refund_amount=최초 예상액(600,000) 유지,
  // received_amount=누적 수령액(200,000), remaining_amount=최초−누적(400,000), history에 회차별 수령액·누적.
  const replanned = { ...base, expected_refund_on: "2026-12-28", status: "waiting", received_amount: 200000, remaining_amount: 400000,
    expected_refund_amount: 600000, responded_at: "2026-12-11T01:00:00+00:00",
    history: [{ response: "partial", at: "2026-12-11T01:00:00+00:00", expected_refund_on: "2026-12-10", received_amount: 200000, remaining_amount: 400000, received_total: 200000, snooze_until: null }] } as unknown as RefundCheck;
  const out = calendarEntries([replanned]);
  const now = out.find((e) => e.kind !== "prior")!;
  assert.equal(now.date, "2026-12-28");
  assert.equal(now.due, 400000);
  assert.equal(now.received, 200000);
  assert.equal(now.carried, true);
  assert.equal(now.resolved, false);
  const prior = out.find((e) => e.kind === "prior")!;
  assert.equal(prior.date, "2026-12-10");
  assert.equal(prior.resolved, true);
  const s = ledgerSummary(out);
  assert.equal(s.due, 400000);
  assert.equal(s.received, 200000);
  assert.equal(s.open, 1);
});

test("summary: unknown amounts are flagged, not counted as zero silently", () => {
  const s = ledgerSummary(calendarEntries([{ ...base, expected_refund_amount: null }, { ...base, case_id: "c2", status: "not_received" }]));
  assert.equal(s.open, 2);
  assert.equal(s.due, 600000);
  assert.equal(s.unknownDue, true);
  assert.equal(s.attention, 1);
});

test("month grid starts on Sunday and pads to full weeks", () => {
  const g = monthGrid(2026, 12); // 2026-12-01 is a Tuesday
  assert.deepEqual(g[0].slice(0, 3), [null, null, "2026-12-01"]);
  assert.ok(g.every((w) => w.length === 7));
  assert.equal(g.flat().filter(Boolean).length, 31);
  assert.deepEqual(shiftMonth({ y: 2026, m: 12 }, 1), { y: 2027, m: 1 });
  assert.deepEqual(shiftMonth({ y: 2026, m: 1 }, -1), { y: 2025, m: 12 });
});

test("initial month is the next open refund day, else today", () => {
  const out = calendarEntries([{ ...base, expected_refund_on: "2027-01-05" }]);
  assert.deepEqual(initialMonth(out, "2026-12-21"), { y: 2027, m: 1 });
  assert.deepEqual(initialMonth([], "2026-12-21"), { y: 2026, m: 12 });
});
