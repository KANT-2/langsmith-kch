import { chromium } from "/home/claude/langsmith-kch/frontend/node_modules/playwright-core/index.mjs";
const OUT = "/home/claude/langsmith-kch/docs/pm/qa/browser-goal-lifecycle-1222";
const API = "http://127.0.0.1:18106", WEB = "http://127.0.0.1:13106";
const CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다.";
const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome" });
const log = [];
async function run(width) {
  const ctx = await b.newContext({ viewport: { width, height: 900 } });
  const p = await ctx.newPage();
  const errs = []; p.on("pageerror", e => errs.push(e.message));
  p.on("dialog", d => d.accept());
  await p.goto(WEB + "/", { waitUntil: "networkidle" });
  const api = async (method, path, body) => {
    const r = await p.evaluate(async ([m, u, bd]) => { const r = await fetch(u, { method: m, credentials: "include", headers: { "Content-Type": "application/json" }, body: bd ? JSON.stringify(bd) : undefined }); return { s: r.status, j: await r.json().catch(() => null) }; }, [method, API + path, body]);
    return r;
  };
  const shot = async (name) => { await p.waitForTimeout(600); await p.screenshot({ path: `${OUT}/${width}_${name}.png`, fullPage: true }); };
  const status = async (gid) => (await api("GET", `/api/goals/${gid}`)).j;
  const overflow = () => p.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  const step = (name, g, extra = {}) => log.push({ width, name, status: g.status, plan: g.plan_version, ...extra });
  // HOLD path: unknown source
  const hold = await api("POST", "/api/notices", { pass_id: "pass-a", body: CLOSURE, channel: "manual" });
  await p.goto(WEB + hold.j.case_url.replace("/api", ""), { waitUntil: "networkidle" }); await p.waitForTimeout(2500);
  await p.getByRole("button", { name: /맡기기/ }).first().click(); await p.waitForURL(/\/goals\//); await p.waitForTimeout(1500);
  const holdGoal = p.url().split("/goals/")[1];
  step("hold", await status(holdGoal), { outbox: (await api("GET", "/api/outbox")).j.length }); await shot("1_hold");
  // ACTION path (official, server side in non-production)
  const act = await api("POST", "/api/notices", { pass_id: "pass-a", body: CLOSURE + " 회원님들께 죄송합니다.", channel: "manual", source_trust: "official" });
  const caseId = act.j.case_id;
  await p.goto(`${WEB}/cases/${caseId}`, { waitUntil: "networkidle" }); await p.waitForTimeout(2500);
  await p.getByRole("button", { name: /맡기기/ }).first().click(); await p.waitForURL(/\/goals\//); await p.waitForTimeout(1500);
  const gid = p.url().split("/goals/")[1];
  let g = await status(gid); step("delegated_waiting_approval", g, { drafts: g.approval.draft_ids.length, outbox: (await api("GET", "/api/outbox")).j.length }); await shot("2_waiting_approval");
  // pause/resume via UI
  await p.getByRole("button", { name: "잠시 멈추기" }).click(); await p.waitForTimeout(1200);
  step("paused", await status(gid)); await shot("3_paused");
  await p.getByRole("button", { name: "다시 이어 가기" }).click(); await p.waitForTimeout(1200);
  step("resumed", await status(gid));
  // partial approval → still waiting
  await api("POST", `/api/drafts/${g.approval.draft_ids[0]}/approve`);
  await p.getByRole("button", { name: "지금 다시 확인" }).click(); await p.waitForTimeout(1500);
  step("one_of_two_approved", await status(gid), { outbox: (await api("GET", "/api/outbox")).j.length }); await shot("4_partial_approval");
  await api("POST", `/api/drafts/${g.approval.draft_ids[1]}/approve`);
  await p.getByRole("button", { name: "지금 다시 확인" }).click(); await p.waitForTimeout(1500);
  step("all_approved_waiting_external", await status(gid), { outbox: (await api("GET", "/api/outbox")).j.length }); await shot("5_waiting_external");
  await api("PUT", `/api/cases/${caseId}/refund-plan`, { expected_refund_on: "2027-01-10" });
  await api("POST", "/api/passes/refund-checks", { as_of: "2027-01-20T09:00:00+09:00" });
  await api("POST", `/api/cases/${caseId}/refund-check`, { response: "partial", received_amount: 800000, client_request_id: "life-0001" });
  await p.getByRole("button", { name: "지금 다시 확인" }).click(); await p.waitForTimeout(1500);
  step("partial_refund_replan", await status(gid)); await shot("6_partial_replan");
  await api("POST", `/api/cases/${caseId}/refund-check`, { response: "received", received_amount: 1120000, client_request_id: "life-0002" });
  await p.getByRole("button", { name: "지금 다시 확인" }).click(); await p.waitForTimeout(1500);
  step("completed", await status(gid), { outbox: (await api("GET", "/api/outbox")).j.length }); await shot("7_completed");
  // cancel path on the hold goal via UI
  await p.goto(`${WEB}/goals/${holdGoal}`, { waitUntil: "networkidle" }); await p.waitForTimeout(1500);
  await p.getByRole("button", { name: "맡긴 일 취소" }).click(); await p.waitForTimeout(1500);
  step("cancelled", await status(holdGoal)); await shot("8_cancelled");
  log.push({ width, overflow: await overflow(), errors: errs });
  await ctx.close();
}
for (const w of [390, 1280]) await run(w);
console.log(JSON.stringify(log));
await b.close();
