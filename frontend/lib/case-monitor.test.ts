import { test } from "node:test";
import assert from "node:assert/strict";
import { caseStartedAt, clearCaseStart, monitorCase } from "./case-monitor.ts";
import type { Case, ProgressEvent } from "./types.ts";
class FakeStream {
  listeners = new Map<string, (event: MessageEvent) => void>(); closed = false; onerror: (() => void) | null = null;
  addEventListener(name: string, fn: (event: MessageEvent) => void) { this.listeners.set(name, fn); }
  close() { this.closed = true; }
  send(step: string, case_id = "one") { this.listeners.get(step)?.({ data: JSON.stringify({ step, case_id, detail: "문제 발생", at: "2026-12-14" }) } as MessageEvent); }
}
const complete = { case_id: "one", decision: "ACTION" } as Case;
const tick = () => new Promise((resolve) => setTimeout(resolve, 5));
function setup(read: () => Promise<Case | null>, maxPolls = 60) {
  const stream = new FakeStream(); const events: ProgressEvent[] = []; const results: Case[] = []; const errors: string[] = []; let fallback = 0;
  const stop = monitorCase({ caseId: "one", streamUrl: "unused", read, createStream: () => stream, onStep: (e) => events.push(e), onReady: (c) => results.push(c), onError: (m) => errors.push(m), onFallback: () => fallback++, delay: 1, maxPolls });
  return { stream, events, results, errors, stop, fallbacks: () => fallback };
}
test("real completion loads result; terminal event closes stream", async () => {
  let ready = false; const run = setup(async () => ready ? complete : null); await tick();
  run.stream.send("precheck.done"); assert.equal(run.events.length, 1);
  ready = true; run.stream.send("case.done"); await tick();
  assert.equal(run.results.length, 1); assert.equal(run.stream.closed, true); run.stop();
});
test("transport errors start one polling loop, 202 continues until 200", async () => {
  let count = 0; const run = setup(async () => ++count >= 3 ? complete : null); await tick();
  run.stream.onerror?.(); run.stream.onerror?.(); await tick(); await tick();
  assert.equal(run.fallbacks(), 1); assert.equal(run.results.length, 1); run.stop();
});
test("terminal server error stops without pretending success", async () => {
  const run = setup(async () => null); run.stream.send("case.error"); await tick();
  assert.equal(run.errors[0], "문제 발생"); assert.equal(run.results.length, 0); assert.equal(run.stream.closed, true);
});
test("cleanup ignores late response and closes stream", async () => {
  let resolve!: (c: Case) => void; const run = setup(() => new Promise<Case>((r) => { resolve = r; }));
  run.stop(); resolve(complete); await tick(); assert.equal(run.results.length, 0); assert.equal(run.stream.closed, true);
});
test("unrelated case events do not advance progress", async () => {
  const run = setup(async () => null); run.stream.send("contract.read", "other");
  assert.equal(run.events.length, 0); run.stop();
});
test("polling has a limit and reports a retryable error", async () => {
  const run = setup(async () => null, 2); run.stream.onerror?.(); await tick(); await tick();
  assert.equal(run.results.length, 0); assert.equal(run.errors.length, 1); run.stop();
});
test("a slow run is announced once and still finishes", async () => {
  const stream = new FakeStream(); const results: Case[] = []; const errors: string[] = []; let slow = 0, ready = false;
  const stop = monitorCase({ caseId: "one", streamUrl: "unused", read: async () => ready ? complete : null, createStream: () => stream, onStep: () => {}, onReady: (c) => results.push(c), onError: (m) => errors.push(m), onFallback: () => {}, onSlow: () => slow++, slowAfter: 1 });
  await tick(); await tick();
  assert.equal(slow, 1); assert.equal(errors.length, 0);
  ready = true; stream.send("case.done"); await tick();
  assert.equal(results.length, 1); stop();
});
test("a finished run is never announced as slow", async () => {
  let slow = 0;
  const stop = monitorCase({ caseId: "one", streamUrl: "unused", read: async () => complete, createStream: () => new FakeStream(), onStep: () => {}, onReady: () => {}, onError: () => {}, onFallback: () => {}, onSlow: () => slow++, slowAfter: 3 });
  await tick(); await tick(); assert.equal(slow, 0); stop();
});

const memory = () => { const m = new Map<string, string>();
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => { m.set(k, v); }, removeItem: (k: string) => { m.delete(k); } }; };
test("a refresh keeps the first start time and a finished case forgets it", () => {
  const s = memory();
  assert.equal(caseStartedAt("one", () => s, 1_000), 1_000);
  assert.equal(caseStartedAt("one", () => s, 61_000), 1_000);
  assert.equal(caseStartedAt("two", () => s, 61_000), 61_000);
  clearCaseStart("one", () => s);
  assert.equal(caseStartedAt("one", () => s, 90_000), 90_000);
});
test("a blocked or broken storage falls back to now", () => {
  const blocked = () => { throw new Error("SecurityError"); };
  assert.equal(caseStartedAt("one", blocked, 5_000), 5_000); clearCaseStart("one", blocked);
  const s = memory(); s.setItem("ttedon.case-start.one", "later"); assert.equal(caseStartedAt("one", () => s, 7_000), 7_000);
  s.setItem("ttedon.case-start.one", "9000"); assert.equal(caseStartedAt("one", () => s, 8_000), 8_000);
});
test("time spent before a refresh counts toward the slow notice", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now: 1_000_000 });
  const run = (startedAt?: number) => { let slow = 0;
    const stop = monitorCase({ caseId: "one", streamUrl: "unused", read: () => new Promise<Case | null>(() => {}), createStream: () => new FakeStream(), onStep: () => {}, onReady: () => {}, onError: () => {}, onFallback: () => {}, onSlow: () => slow++, startedAt });
    return { stop, count: () => slow }; };
  const refreshed = run(1_000_000 - 60_000), late = run(1_000_000 - 200_000), fresh = run();
  t.mock.timers.tick(2_999); assert.equal(late.count(), 0);
  t.mock.timers.tick(1); assert.equal(late.count(), 1); assert.equal(refreshed.count(), 0);
  t.mock.timers.tick(27_000); assert.equal(refreshed.count(), 1); assert.equal(fresh.count(), 0);
  t.mock.timers.tick(60_000); assert.equal(fresh.count(), 1);
  refreshed.stop(); late.stop(); fresh.stop();
});
