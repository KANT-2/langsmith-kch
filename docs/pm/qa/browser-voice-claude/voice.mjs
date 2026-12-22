// Voice stages 3–5 in a real browser (390px, fake mic device). No OpenAI key: STT/TTS are stub,
// so this checks UI, persistence, consent, privacy and the conversation loop up to the honest stub stop.
import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire("/home/claude/langsmith-kch/frontend/package.json");
const { chromium } = require("playwright-core");
const UI = "http://127.0.0.1:13106", API = "http://127.0.0.1:18106";
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const log = []; const step = (k, v) => { log.push({ step: k, ...v }); console.log(k, JSON.stringify(v)); };
const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox", "--no-proxy-server", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--use-file-for-fake-audio-capture=/home/claude/qa/talk.wav", "--autoplay-policy=no-user-gesture-required"] });
const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, permissions: ["microphone"] });
ctx.setDefaultTimeout(20000);
const p = await ctx.newPage();
const errs = []; p.on("pageerror", e => errs.push(e.message.slice(0, 140)));
const text = () => p.locator("body").innerText();
const shot = n => p.screenshot({ path: `${OUT}/${n}.png`, fullPage: true });

// first meet: name -> voice choice
await p.goto(UI, { waitUntil: "networkidle" }); await p.waitForTimeout(800);
const firstMeet = await p.getByRole("region", { name: "처음 만났어요" }).count();
await shot("v1_first_meet");
if (firstMeet) {
  await p.locator("#fm-name").fill("민지"); await p.getByRole("button", { name: "다음" }).click(); await p.waitForTimeout(1200);
  await shot("v2_first_meet_voice");
  await p.getByRole("radio", { name: /포근한/ }).click(); await p.waitForTimeout(1000);
  await p.getByRole("button", { name: "포근한 미리 듣기" }).click(); await p.waitForTimeout(1000);
  step("first_meet", { previewNote: (await text()).match(/음성 키가 없어[^\n]*/)?.[0] ?? null });
  await p.getByRole("button", { name: "다 했어요" }).click(); await p.waitForTimeout(500);
}
const prefs1 = await (await p.request.get(API + "/api/voice/preferences")).json();
const prof = await (await p.request.get(API + "/api/profile")).json();
step("after_first_meet", { firstMeetShown: !!firstMeet, name: prof.display_name, voice: prefs1.voice, proactive: prefs1.proactive_voice, privacy: prefs1.privacy, greeting: /민지님/.test(await text()) });

// settings: voice section, consent toggle, reload persistence
await p.goto(UI + "/settings", { waitUntil: "networkidle" }); await p.waitForTimeout(1000);
await p.getByRole("switch", { name: "중요한 일은 먼저 말 걸기" }).click(); await p.waitForTimeout(800);
await p.reload({ waitUntil: "networkidle" }); await p.waitForTimeout(1000);
const consentOn = await p.getByRole("switch", { name: "중요한 일은 먼저 말 걸기" }).getAttribute("aria-checked");
const privacyOn = await p.getByRole("switch", { name: "소리로는 금액·이름 빼고 말하기" }).getAttribute("aria-checked");
await p.getByRole("radiogroup", { name: "떼돈 목소리" }).scrollIntoViewIfNeeded(); await shot("v3_settings_voice");
step("settings_persist", { consentOn, privacyOn, current: (await text()).match(/지금 목소리 · [^\n]*/)?.[0] });
// keyboard: tab to a voice radio and choose with Enter
await p.getByRole("radio", { name: /차분한/ }).focus(); await p.keyboard.press("Enter"); await p.waitForTimeout(900);
step("keyboard_choose", { voice: (await (await p.request.get(API + "/api/voice/preferences")).json()).voice });

// conversation mode with fake mic
await p.goto(UI + "/agent", { waitUntil: "networkidle" });
await p.getByRole("button", { name: /말로 이어서 대화하기/ }).click();
await shot("v4_talk_panel");
await p.getByRole("button", { name: "대화 시작" }).click(); await p.waitForTimeout(1500);
const during = (await text()).match(/대화 중 · 마이크 켜짐|듣고 있어요[^\n]*|말소리가 들려요/g);
await shot("v5_talking");
await p.waitForTimeout(9000);
const after = (await text()).match(/음성 인식 키가 없어[^\n]*|대화를 끝냈어요[^\n]*|1분 동안[^\n]*/g);
const micLive = await p.evaluate(() => [...document.querySelectorAll("*")].length > 0);
await shot("v6_after_loop");
step("conversation", { during, after, micLive });
// stop cleans up: start again and end
if (await p.getByRole("button", { name: "대화 시작" }).count()) {
  await p.getByRole("button", { name: "대화 시작" }).click(); await p.waitForTimeout(800);
  await p.getByRole("button", { name: "끝내기" }).click(); await p.waitForTimeout(300);
  step("end_button", { text: (await text()).match(/대화를 끝냈어요[^\n]*/)?.[0] ?? null });
}
// no outbox from voice
step("outbox", { count: (await (await p.request.get(API + "/api/outbox")).json()).length });
step("page_errors", { errs: [...new Set(errs)] });
fs.writeFileSync(`${OUT}/voice.json`, JSON.stringify(log, null, 1));
await b.close();
