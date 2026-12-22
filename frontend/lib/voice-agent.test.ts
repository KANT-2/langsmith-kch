import test from "node:test";
import assert from "node:assert/strict";
import { BARGE_IN_FACTOR, CONVERSATION_LIMITS, DEFAULT_VAD, VOICE_FACE, conversationError, conversationLimit, expressionFace, rmsOf, vadInit, vadStep, type VadState, type VadEvent } from "./voice-agent.ts";

function feed(levels: [number, number][], playing = false): VadEvent[] {
  let s: VadState = vadInit(0); const out: VadEvent[] = [];
  for (const [t, rms] of levels) { const [n, e] = vadStep(s, rms, t, DEFAULT_VAD, playing); s = n; if (e) out.push(e); }
  return out;
}
const span = (from: number, to: number, rms: number, step = 50): [number, number][] => { const r: [number, number][] = []; for (let t = from; t <= to; t += step) r.push([t, rms]); return r; };

test("speech start needs sustained loudness, end needs sustained silence", () => {
  assert.deepEqual(feed([...span(0, 1500, 0.1), ...span(1550, 3000, 0.001)]), ["speech_start", "speech_end"]);
});

test("a short cough is not a turn", () => {
  assert.deepEqual(feed([...span(0, 60, 0.1), ...span(110, 2000, 0.001)]), []);
  assert.deepEqual(feed([...span(0, 250, 0.1), ...span(300, 2000, 0.001)]), ["speech_start", "speech_too_short"]);
});

test("long monologue is cut at the upload limit", () => {
  assert.deepEqual(feed(span(0, DEFAULT_VAD.maxSpeechMs + 500, 0.1, 500)), ["speech_start", "speech_max"]);
});

test("while the reply plays, speaker echo below the raised threshold is ignored but real barge-in counts", () => {
  const echo = DEFAULT_VAD.startRms * 1.5;
  assert.ok(echo < DEFAULT_VAD.startRms * BARGE_IN_FACTOR);
  assert.deepEqual(feed(span(0, 1500, echo), true), []);
  assert.deepEqual(feed(span(0, 300, DEFAULT_VAD.startRms * 3), true), ["speech_start"]);
});

test("rms of silence and a full-scale square wave", () => {
  assert.equal(rmsOf(new Float32Array(10)), 0);
  assert.equal(rmsOf([1, -1, 1, -1]), 1);
});

test("conversation stops at time, turn and idle limits", () => {
  assert.equal(conversationLimit(0, 0, 0, 1000), null);
  assert.equal(conversationLimit(0, 0, CONVERSATION_LIMITS.maxMs, CONVERSATION_LIMITS.maxMs), "time");
  assert.equal(conversationLimit(0, CONVERSATION_LIMITS.maxTurns, 0, 10), "turns");
  assert.equal(conversationLimit(0, 1, 0, CONVERSATION_LIMITS.idleEndMs), "idle");
});

test("server refusals end the conversation, transient failures retry", () => {
  assert.equal(conversationError(429).retry, false);
  assert.equal(conversationError(503).retry, false);
  assert.equal(conversationError(502).retry, true);
  assert.equal(conversationError(null).retry, true);
});

test("character faces follow agent state, not decoration", () => {
  assert.equal(expressionFace("caution"), VOICE_FACE.caution);
  assert.equal(expressionFace(undefined), VOICE_FACE.speaking);
  assert.notEqual(VOICE_FACE.thinking, VOICE_FACE.speaking);
});

test("conversation context carries the last turns without storing them", async () => {
  const { contextual } = await import("./voice-agent.ts");
  assert.equal(contextual([], "안녕"), "안녕");
  const out = contextual([{ me: "친구 B 언제 갚기로 했지?", reply: "1월 25일이에요." }], "그럼 지금 얼마 남았어?");
  assert.ok(out.includes("이전 질문: 친구 B") && out.endsWith("지금 질문: 그럼 지금 얼마 남았어?"));
  assert.ok(contextual(Array(3).fill({ me: "가".repeat(500), reply: "나".repeat(500) }), "질문").length <= 2000);
});
