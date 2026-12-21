import test from "node:test";
import assert from "node:assert/strict";
import { koreanVoices, pickEngines, prosody, resolveVoice, speakable } from "./browser-voice.ts";

const env = (o: Partial<{ hasSynthesis: boolean; hasRecognition: boolean; serverSpeech: boolean; serverStt: boolean }>) =>
  ({ hasSynthesis: false, hasRecognition: false, serverSpeech: false, serverStt: false, ...o });

test("without server speech the browser engine is used, never a fake server success", () => {
  assert.deepEqual(pickEngines(env({ hasSynthesis: true, hasRecognition: true })), { speak: "browser", listen: "browser" });
  assert.deepEqual(pickEngines(env({ serverSpeech: true, serverStt: true, hasSynthesis: true })), { speak: "server", listen: "server" });
  assert.deepEqual(pickEngines(env({})), { speak: "text", listen: "text" });
  assert.deepEqual(pickEngines(env({ serverSpeech: true, hasSynthesis: true, hasRecognition: true }), "browser"), { speak: "browser", listen: "browser" });
});

test("only installed Korean voices are offered and a missing saved voice is not forced", () => {
  const vs = [{ name: "Samantha", lang: "en-US" }, { name: "Yuna", lang: "ko-KR", localService: true }, { name: "Google 한국의", lang: "ko-KR" }];
  assert.deepEqual(koreanVoices(vs).map((v) => v.name), ["Yuna", "Google 한국의"]);
  assert.equal(resolveVoice(vs, "Google 한국의")?.name, "Google 한국의");
  assert.equal(resolveVoice(vs, "없는 목소리")?.name, "Yuna");
  assert.equal(resolveVoice([{ name: "Samantha", lang: "en-US" }], null), null);
});

test("amounts are read naturally without changing the stored value", () => {
  assert.equal(speakable("남은 금액 1,620,000원이에요"), "남은 금액 162만 원이에요");
  assert.equal(speakable("192만 원"), "192만 원");
  assert.equal(speakable("30000원"), "3만 원");
  assert.equal(speakable("12,500원"), "1만 2,500 원");
});

test("style prosody stays within a small range", () => {
  for (const s of ["calm", "bright", "careful", "relief", "unknown"]) { const p = prosody(s); assert.ok(p.rate >= 0.85 && p.rate <= 1.1 && p.pitch >= 0.95 && p.pitch <= 1.1); }
});
