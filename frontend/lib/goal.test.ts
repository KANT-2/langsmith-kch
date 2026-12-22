import test from "node:test";
import assert from "node:assert/strict";
import { GOAL_STATUS, goalStatus, stepSummary } from "./goal.ts";

test("every server goal state has a label and face", () => {
  for (const s of ["running", "waiting_approval", "waiting_external", "partial", "replan_needed", "retrying", "on_hold", "paused", "completed", "cancelled"]) {
    assert.ok(GOAL_STATUS[s]?.label, s);
  }
  assert.equal(goalStatus("unknown").label, GOAL_STATUS.waiting_external.label);
});

test("step summaries use server numbers only", () => {
  assert.equal(stepSummary("track_refund", { expected_refund_on: "2027-01-10", received: 300000, remaining: 1620000 }), "예정일 2027.01.10 · 받은 300,000원 · 남은 1,620,000원");
  assert.equal(stepSummary("agent_review", { reason: "no_model_key" }), "AI 키가 없어 건너뛰었어요");
  assert.equal(stepSummary("search_evidence", { citations: [] }), null);
});
