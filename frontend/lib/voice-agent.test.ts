import test from "node:test";
import assert from "node:assert/strict";
import { BARGE_IN_FACTOR, CONVERSATION_LIMITS, DEFAULT_VAD, MAX_CONSECUTIVE_ERRORS, VOICE_FACE, briefFace, conversationError, conversationLimit, expressionFace, restoreListeningAfterPlayback, rmsOf, sttFailureAction, turnFace, vadInit, vadStep, type VadState, type VadEvent } from "./voice-agent.ts";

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

test("STT 502 retries twice then falls back to browser speech; 503 falls back at once", () => {
  // 503(로컬 패키지 없음·운영 키 없음): 재시도 없이 바로 브라우저 음성 인식으로
  assert.equal(sttFailureAction(503, 1, true), "browser");
  assert.equal(sttFailureAction(503, 1, false), "continue"); // 브라우저 인식이 없으면 기존 종료 안내
  // 502(OpenAI 음성 모델 404 등): 1·2회 실패까지는 재시도하고, 3회째에 브라우저 음성 인식으로
  assert.equal(sttFailureAction(502, 1, true), "continue");
  assert.equal(sttFailureAction(502, MAX_CONSECUTIVE_ERRORS, true), "continue");
  assert.equal(sttFailureAction(502, MAX_CONSECUTIVE_ERRORS + 1, true), "browser");
  assert.equal(sttFailureAction(502, MAX_CONSECUTIVE_ERRORS + 1, false), "continue");
  // 한도·세션 오류는 브라우저 음성으로 넘기지 않는다
  assert.equal(sttFailureAction(429, 5, true), "continue");
  assert.equal(sttFailureAction(401, 5, true), "continue");
});

test("character faces follow agent state, not decoration", () => {
  assert.equal(expressionFace("caution"), VOICE_FACE.caution);
  assert.equal(expressionFace(undefined), VOICE_FACE.speaking);
  assert.notEqual(VOICE_FACE.thinking, VOICE_FACE.speaking);
});

test("turn and briefing faces follow loading / speaking / pending / error", () => {
  assert.equal(turnFace({}), "E07");
  assert.equal(turnFace({ pending: true }), "E09");
  assert.equal(turnFace({ speech: "loading" }), VOICE_FACE.thinking);
  assert.equal(turnFace({ speech: "playing" }), VOICE_FACE.speaking);
  assert.equal(turnFace({ error: "실패" }), "E14");
  assert.equal(turnFace({ error: "실패", speech: "playing" }), "E14");
  assert.equal(briefFace("loading"), VOICE_FACE.thinking);
  assert.equal(briefFace("playing"), VOICE_FACE.speaking);
  assert.equal(briefFace("idle"), "E15");
});

test("after barge-in, an old playback finishing must not overwrite the new turn state", () => {
  // 정상: 재생 중이었고 끊기지 않았으면 다시 듣기로
  assert.equal(restoreListeningAfterPlayback({ phase: "speaking", intentAbort: false }), true);
  // 끼어들기(abort)됐거나 새 발화가 hearing/thinking/listening 상태를 가져갔으면 덮지 않는다
  assert.equal(restoreListeningAfterPlayback({ phase: "speaking", intentAbort: true }), false);
  assert.equal(restoreListeningAfterPlayback({ phase: "hearing", intentAbort: false }), false);
  assert.equal(restoreListeningAfterPlayback({ phase: "thinking", intentAbort: false }), false);
  assert.equal(restoreListeningAfterPlayback({ phase: "idle", intentAbort: false }), false);
});

test("conversation context carries the last turns without storing them", async () => {
  const { contextual } = await import("./voice-agent.ts");
  assert.equal(contextual([], "안녕"), "안녕");
  const out = contextual([{ me: "친구 B 언제 갚기로 했지?", reply: "1월 25일이에요." }], "그럼 지금 얼마 남았어?");
  assert.ok(out.includes("이전 질문: 친구 B") && out.endsWith("지금 질문: 그럼 지금 얼마 남았어?"));
  assert.ok(contextual(Array(3).fill({ me: "가".repeat(500), reply: "나".repeat(500) }), "질문").length <= 2000);
});
