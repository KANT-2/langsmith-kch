import { chromium } from "/home/claude/langsmith-kch/frontend/node_modules/playwright-core/index.mjs";
const OUT = "/home/claude/langsmith-kch/docs/pm/qa/browser-ui-0430";
const API = "http://127.0.0.1:18106", WEB = "http://127.0.0.1:13106";
const CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다.";
const FIX = "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다.";
const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome" });
const res = [];
for (const w of [320, 390, 768, 1280]) {
  const ctx = await b.newContext({ viewport: { width: w, height: 900 } });
  const p = await ctx.newPage(); const errs = []; p.on("pageerror", e => errs.push(e.message));
  await p.goto(WEB + "/", { waitUntil: "networkidle" });
  const api = (m, u, bd) => p.evaluate(async ([m, u, bd]) => { const r = await fetch(u, { method: m, credentials: "include", headers: { "Content-Type": "application/json" }, body: bd ? JSON.stringify(bd) : undefined }); return { s: r.status, j: await r.json().catch(() => null) }; }, [m, API + u, bd]);
  const done = async (u) => { let r = await api("GET", u); for (let i = 0; i < 20 && r.s === 202; i++) { await p.waitForTimeout(400); r = await api("GET", u); } return r.j; };
  const a = await api("POST", "/api/notices", { pass_id: "pass-a", body: CLOSURE, source_trust: "official" });
  const c1 = await done(a.j.case_url);
  const hold = await api("POST", "/api/notices", { pass_id: "pass-a", body: "연남점 문 닫는다던데 맞나요?", channel: "manual" });
  const holdCase = await done(hold.j.case_url);
  const fix = await api("POST", "/api/notices", { pass_id: "pass-a", body: FIX, source_trust: "official", corrects_notice_id: c1.notice_id });
  const c2 = await done(fix.j.case_url);
  const pages = { home: "/", passes: "/passes", pass: "/passes/pass-a", hold: `/cases/${holdCase.case_id}`, corrected: `/cases/${c2.case_id}`, agent: "/agent", settings: "/settings", notifications: "/notifications", records: "/records", refund_calendar: "/refunds" };
  const row = { width: w };
  for (const [k, path] of Object.entries(pages)) {
    const r = await p.goto(WEB + path, { waitUntil: "networkidle" }); await p.waitForTimeout(900);
    const txt = await p.locator("body").innerText();
    row[k] = { status: r?.status(), overflow: await p.evaluate(() => document.documentElement.scrollWidth > innerWidth) };
    if (k === "hold") row[k].change_condition = txt.includes("판단이 바뀌려면");
    if (k === "corrected") row[k].impact = txt.includes("정정으로 바뀐 것");
    if (k === "pass") row[k].claims = txt.includes("출처별로 들어온 소식");
    if (["hold", "corrected", "pass"].includes(k)) await p.screenshot({ path: `${OUT}/${w}_${k}.png`, fullPage: true });
  }
  row.outbox = (await api("GET", "/api/outbox")).j.length; row.errors = errs;
  res.push(row); await ctx.close();
}
console.log(JSON.stringify(res));
await b.close();
