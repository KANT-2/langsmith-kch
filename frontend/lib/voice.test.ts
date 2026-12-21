import test from "node:test";
import assert from "node:assert/strict";
import { ApiError } from "./api.ts";
import { clock, formatFromMime, micErrorMessage, pickRecordingFormat, recordingBlocker, speechOutcome, sttErrorMessage, transcriptOutcome } from "./voice.ts";

test("stub or fallback transcripts are never treated as recognised speech", () => {
  assert.deepEqual(transcriptOutcome({ transcript: "안녕하세요", provider: "stub" }), { kind: "no_key" });
  assert.deepEqual(transcriptOutcome({ transcript: "안녕하세요", provider: "stub", warning: "OpenAI STT 호출 실패(URLError) — 스텁으로 대체" }), { kind: "fallback" });
  assert.deepEqual(transcriptOutcome({ transcript: "내 이용권", provider: "openai", warning: "x" }), { kind: "fallback" });
  assert.deepEqual(transcriptOutcome({ transcript: "  ", provider: "openai" }), { kind: "empty" });
  assert.deepEqual(transcriptOutcome({ transcript: " 내 이용권 보여 줘 ", provider: "openai" }), { kind: "real", text: "내 이용권 보여 줘" });
});

test("stub silence is never played as speech", () => {
  assert.equal(speechOutcome({ provider: "stub", audio_base64: "UklGRg==" }).kind, "no_key");
  assert.equal(speechOutcome({ provider: "stub", warning: "OpenAI TTS 호출 실패", audio_base64: "UklGRg==" }).kind, "fallback");
  assert.equal(speechOutcome({ provider: "openai", audio_base64: null }).kind, "fallback");
  assert.equal(speechOutcome({ provider: "openai", audio_base64: "SUQz" }).kind, "real");
});

test("picks a recording format the server accepts", () => {
  assert.equal(pickRecordingFormat((m) => m.startsWith("audio/webm"))?.ext, "webm");
  assert.equal(pickRecordingFormat((m) => m === "audio/mp4")?.ext, "m4a"); // Safari
  assert.equal(pickRecordingFormat(() => false), null);
  assert.equal(pickRecordingFormat(() => { throw new Error("x"); }), null);
  const webm = pickRecordingFormat(() => true)!;
  assert.equal(formatFromMime("audio/mp4;codecs=mp4a.40.2", webm).ext, "m4a");
  assert.equal(formatFromMime("", webm).ext, "webm");
});

test("explains blocked microphones and failed uploads", () => {
  assert.match(recordingBlocker({ secure: false, hasMedia: true, hasRecorder: true })!, /https/);
  assert.match(recordingBlocker({ secure: true, hasMedia: true, hasRecorder: false })!, /지원하지/);
  assert.equal(recordingBlocker({ secure: true, hasMedia: true, hasRecorder: true }), null);
  assert.match(micErrorMessage({ name: "NotAllowedError" }), /권한/);
  assert.match(micErrorMessage({ name: "NotFoundError" }), /찾지/);
  assert.match(sttErrorMessage(new ApiError(413, { error: "file_too_large" })), /길어요/);
  assert.match(sttErrorMessage(new ApiError(502, { error: "stt_failed" })), /바꾸지/);
  assert.match(sttErrorMessage(new ApiError(503, { error: "voice_not_configured" })), /아직 설정되지/);
  assert.match(sttErrorMessage(new ApiError(429, { error: "voice_budget_exceeded" })), /한 시간에/);
  assert.match(sttErrorMessage(new TypeError("fetch")), /닿지/);
  assert.equal(clock(65.4), "1:05");
});
