// 승인 유효기간·다시 확인·목표 변경을 #106 서버 코드와 실제 화면으로 확인한다. 응답을 꾸미지 않고 서버의 승인 시계만 옮긴다.
// 서버: e2e/approval_clock_server.py (CLOCK_FILE 공유) · 사용: CLOCK_FILE=/tmp/clock node e2e/ux-approval.mjs
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");
const UI = process.env.UI_URL || "http://127.0.0.1:13106", API = process.env.API_URL || "http://127.0.0.1:18106", OUT = process.env.OUT || "/tmp/ux-approval", CLOCK = process.env.CLOCK_FILE;
for (const url of [UI, API]) if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(url)) throw new Error("로컬 주소만 허용");
if (!CLOCK) throw new Error("CLOCK_FILE이 필요해요");
mkdirSync(OUT, { recursive: true });
const server = (hours) => writeFileSync(CLOCK, String(hours * 3600));
const rows = [], CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다.";
const browser = await chromium.launch({ args: ["--lang=ko-KR"], ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}) });
const REVERIFY = "지금 자료로 다시 확인하기", REVIEW = "승인하기", APPROVE = "승인하고 저장하기";
/** 한 장면: 새 사용자로 요청서를 만들고 화면을 연다. uiHours는 브라우저 시계를 앞으로 돌린 시간. */
async function scene(name, { uiHours = 0, before }, act) {
  server(0);
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, reducedMotion: "reduce" }); ctx.setDefaultTimeout(8000);
  try {
    await ctx.request.post(`${API}/api/session`);
    const call = async (method, path, data, okay = true) => { const r = await ctx.request.fetch(API + path, { method, data }); const j = await r.json().catch(() => null); if (okay && r.status() >= 400) throw new Error(`${method} ${path} ${r.status()} ${JSON.stringify(j)?.slice(0, 200)}`); return okay ? j : { status: r.status(), body: j }; };
    const notice = async () => { const n = await call("POST", "/api/notices", { pass_id: "pass-a", body: CLOSURE, source_trust: "official", channel: "manual" });
      for (let i = 0; i < 80; i++) { const c = await call("GET", `/api/cases/${n.case_id}`); if (c?.decision) return c; await new Promise((r) => setTimeout(r, 100)); } throw new Error("사건이 끝나지 않음"); };
    const kase = await notice(), drafts = await call("GET", `/api/cases/${kase.case_id}/drafts`);
    const goal = async (g) => { const p = await call("GET", "/api/passes/pass-a/preference"); await call("PUT", "/api/passes/pass-a/preference", { goal: g, expected_version: p.version, confirmed_at: new Date().toISOString() }); };
    const c = { ctx, call, notice, goal, kase, drafts, outbox: async () => (await call("GET", "/api/outbox")).length };
    if (before) await before(c);
    const page = await ctx.newPage(), sent = [];
    page.on("request", (r) => { const m = r.method() === "POST" && r.url().match(/\/api\/drafts\/([^/]+)\/(approve|reverify)$/); if (m) sent.push(`${m[2]} ${m[1]}`); });
    if (uiHours) await page.clock.install({ time: new Date(Date.now() + uiHours * 3600e3) });
    await page.goto(`${UI}/cases/${kase.case_id}?view=drafts`, { waitUntil: "networkidle" });
    const has = async (label) => page.getByRole("button", { name: label, exact: true }).count(), text = async () => page.evaluate(() => document.body.innerText);
    const must = (ok, why) => { if (!ok) throw new Error(why); };
    await act({ ...c, page, sent, has, text, must, press: (label) => page.getByRole("button", { name: label, exact: true }).first().click() });
    await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true });
    rows.push({ name, ok: true });
  } catch (e) { rows.push({ name, ok: false, detail: e.message.slice(0, 300) }); } finally { await ctx.close(); server(0); }
}
const ONE = "article";
await scene("1_만료_다시확인_다시승인", { uiHours: 25 }, async (s) => {
  server(25); const { page, must, drafts } = s;
  must(await s.has(REVIEW) === 0, "만료인데 승인 버튼이 보임"); must(await s.has(REVERIFY) === drafts.length, "다시 확인 버튼이 없음");
  await page.screenshot({ path: `${OUT}/1a_만료.png`, fullPage: true });
  await page.locator(ONE).first().getByRole("button", { name: REVERIFY }).click(); await page.getByText("다시 확인했어요. 바뀐 것이 없어요").waitFor();
  must(await s.outbox() === 0, "다시 확인만 했는데 저장됨"); must(await s.has(REVIEW) === 1, "다시 확인한 요청서만 승인할 수 있어야 함");
  await page.screenshot({ path: `${OUT}/1b_다시확인.png`, fullPage: true });
  const old = s.sent[0].split(" ")[1]; await s.press(REVIEW); await s.press(APPROVE); await page.getByText("이렇게 직접 내요").first().waitFor();
  const used = s.sent.find((x) => x.startsWith("approve")).split(" ")[1];
  must(used !== old, "옛 번호로 승인함"); must(await s.outbox() === 1, "저장이 1건이 아님");
  must((await s.call("POST", `/api/drafts/${old}/approve`, undefined, false)).status === 409, "옛 번호 승인이 막히지 않음"); must(await s.outbox() === 1, "두 번 저장됨");
});
await scene("2_기기시계만빠름", { uiHours: 25 }, async (s) => {
  await s.press(REVERIFY); await s.page.getByText("아직 승인 기간이 남아 있어요").waitFor(); s.must(await s.has(REVIEW) === 1, "서버가 기간 안이라 했는데 승인할 수 없음");
});
await scene("3_서버만만료로판정", {}, async (s) => {
  s.must(await s.has(REVIEW) === s.drafts.length, "승인 버튼이 없음"); server(25); await s.press(REVIEW); await s.press(APPROVE); await s.page.getByText("24시간이 지났어요").first().waitFor();
  s.must(await s.has(REVERIFY) === 1 && await s.outbox() === 0, "다시 확인으로 이어지지 않음");
});
await scene("4_만료뒤_이용기록바뀜", { uiHours: 25 }, async (s) => {
  server(25); await s.call("POST", "/api/passes/pass-a/usage", { used_sessions: 9, on: new Date().toISOString().slice(0, 10) });
  await s.press(REVERIFY); await s.page.getByText("결제·이용 기록이 바뀌었어요").waitFor(); await s.page.waitForTimeout(500);
  s.must(await s.outbox() === 0, "저장됨"); s.must(!s.sent.some((x) => x.startsWith("approve")), "승인이 요청됨");
});
await scene("5_승인창연채로_목표바뀜", {}, async (s) => {
  await s.press(REVIEW); await s.page.getByRole("dialog").waitFor(); await s.goal("continue_using"); await s.press(APPROVE);
  await s.page.getByText("확인된 목표가 바뀌었어요").waitFor(); await s.page.getByText("이 요청서는 이제 쓸 수 없어요.").waitFor();
  s.must(await s.has(REVIEW) === 0 && await s.has(APPROVE) === 0 && await s.has(REVERIFY) === 0, "옛 승인 버튼이 남음"); s.must(await s.outbox() === 0, "저장됨");
  for (const d of s.drafts) for (const a of ["approve", "reverify"]) s.must((await s.call("POST", `/api/drafts/${d.draft_id}/${a}`, undefined, false)).status === 409, `옛 번호 ${a}가 됨`);
});
await scene("6_목표바꾸고_돌아옴", {}, async (s) => {
  await s.press(REVIEW); await s.page.getByRole("dialog").waitFor(); await s.goal("continue_using"); await s.page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await s.page.getByText("이 요청서는 이제 쓸 수 없어요.").waitFor(); s.must(await s.has(REVIEW) === 0 && await s.has(APPROVE) === 0, "열려 있던 승인 창이나 버튼이 남음");
});
await scene("7_다시넣으면_새요청서", { before: (c) => c.goal("want_to_end") }, async (s) => {
  await s.page.getByRole("link", { name: "받은 소식 다시 넣기" }).waitFor(); const c = await s.notice(), list = await s.call("GET", `/api/cases/${c.case_id}/drafts`);
  s.must(c.case_id !== s.kase.case_id && c.decision === "ACTION" && list.length > 0, `새 요청서가 없음 ${c.decision} ${list.length}`);
  await s.page.goto(`${UI}/cases/${c.case_id}?view=drafts`, { waitUntil: "networkidle" }); s.must(await s.has(REVIEW) === list.length, "새 요청서를 승인할 수 없음");
});
await scene("8_만료뒤_글만고침", { uiHours: 25 }, async (s) => {
  server(25); await s.press("본문 고치기"); const box = s.page.getByLabel("요청서 본문 고치기"); await box.fill(`${await box.inputValue()}\n빠른 답변 부탁드립니다.`); await s.press("고친 요청서 저장하기"); await s.page.getByText("고친 요청서를 저장했어요").waitFor();
  s.must(await s.has(REVIEW) === 0 && await s.has(REVERIFY) === s.drafts.length, "글만 고쳤는데 승인할 수 있음");
});
await browser.close();
const bad = rows.filter((r) => !r.ok); console.log(JSON.stringify({ total: rows.length, passed: rows.length - bad.length, failed: bad }, null, 1)); process.exitCode = bad.length ? 1 : 0;
