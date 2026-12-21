// UI-02 성격 확인: 같은 차용 화면을 두 탭에서 연 뒤 한 탭이 먼저 저장하면,
// 다른 탭의 오래된 저장은 409로 거절되고 선호가 바뀌지 않는다. 홈 '먼저 챙길 일'·차용 목표 카드도 본다.
import { chromium } from "/home/claude/langsmith-kch/frontend/node_modules/playwright-core/index.mjs";
const OUT = "/home/claude/langsmith-kch/docs/pm/qa/browser-pref-version-1222";
const API = "http://127.0.0.1:18106", WEB = "http://127.0.0.1:13106";
const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome" });
const ctx = await b.newContext({ viewport: { width: 390, height: 900 } });
const p1 = await ctx.newPage(), p2 = await ctx.newPage();
const errs = []; for (const p of [p1, p2]) p.on("pageerror", e => errs.push(e.message));
await p1.goto(WEB + "/", { waitUntil: "networkidle" });
const api = (m, u, bd) => p1.evaluate(async ([m, u, bd]) => { const r = await fetch(u, { method: m, credentials: "include", headers: { "Content-Type": "application/json" }, body: bd ? JSON.stringify(bd) : undefined }); return { s: r.status, j: await r.json().catch(() => null) }; }, [m, API + u, bd]);
const loan = await api("POST", "/api/loans", { counterparty_ref: "친구 B", principal: 1000000, due_on: "2027-01-25", interest_kind: "none_explicit", interest_basis: "메신저 무이자 약속", funded: true });
const id = loan.j.loan.loan_id;
await api("PUT", `/api/loans/${id}/preference`, { reminder: "d3", tone: "warm" });
const r = {};
for (const p of [p1, p2]) { await p.goto(`${WEB}/loans/${id}`, { waitUntil: "networkidle" }); await p.waitForTimeout(1000); }
r.version_before = (await api("GET", `/api/loans/${id}`)).j.preference.version;
await p1.getByRole("button", { name: "당일", exact: false }).first().click().catch(async () => { await p1.getByRole("group", { name: "상환 알림" }).getByRole("button").nth(1).click(); });
await p1.waitForTimeout(1200);
const mid = (await api("GET", `/api/loans/${id}`)).j.preference;
r.after_tab1 = { reminder: mid.reminder, tone: mid.tone, version: mid.version };
// 탭2는 아직 옛 버전을 들고 있다
await p2.getByRole("group", { name: "상환 알림" }).getByRole("button").nth(2).click(); await p2.waitForTimeout(1200);
r.tab2_alert = await p2.locator("[role=alert]").allInnerTexts();
const end = (await api("GET", `/api/loans/${id}`)).j.preference;
r.after_tab2 = { reminder: end.reminder, tone: end.tone, version: end.version };
await p2.screenshot({ path: OUT + "/1_stale_tab_rejected.png", fullPage: true });
r.goal_card = await p1.locator("body").innerText().then(t => /맡긴 일|상환/.test(t));
const l2 = await api("POST", "/api/loans", { counterparty_ref: "동료 C", principal: 300000, due_on: "2027-01-20", interest_kind: "none_explicit", interest_basis: "메신저 무이자 약속", funded: true });
await api("PUT", `/api/loans/${l2.j.loan.loan_id}/preference`, { reminder: "d3", goal: "deadline_matters" });
r.tick = (await api("POST", "/api/loans/deadline-tick", { as_of: "2027-01-22T09:00:00+09:00" })).s;
r.goals = [(await api("POST", "/api/loan-goals", { loan_id: id })).s, (await api("POST", "/api/loan-goals", { loan_id: l2.j.loan.loan_id })).s];
r.priorities_api = (await api("GET", "/api/priorities")).j;
await p1.goto(WEB + "/", { waitUntil: "networkidle" }); await p1.waitForTimeout(1500);
r.home_priorities = await p1.locator("body").innerText().then(t => t.includes("먼저 챙길 일"));
await p1.screenshot({ path: OUT + "/2_home_priorities.png", fullPage: true });
r.outbox = (await api("GET", "/api/loan-outbox")).j.length;
r.overflow = await p1.evaluate(() => document.documentElement.scrollWidth > innerWidth);
r.errors = errs;
console.log(JSON.stringify(r, null, 1));
await b.close();
