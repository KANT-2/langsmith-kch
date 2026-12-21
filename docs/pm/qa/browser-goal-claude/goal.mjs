// 맡긴 일 실제 상태 전이 (390px, 로컬 비운영, 키 없음). 화면 문구가 아니라 서버 상태와 함께 기록.
import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire("/home/claude/langsmith-kch/frontend/package.json");
const { chromium } = require("playwright-core");
const UI = "http://127.0.0.1:13106", API = "http://127.0.0.1:18106";
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const log = []; const step = (k, v) => { log.push({ step: k, ...v }); console.log(k, JSON.stringify(v)); };
const b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox", "--no-proxy-server"] });
const p = await (await b.newContext({ viewport: { width: 390, height: 844 } })).newPage();
p.setDefaultTimeout(20000);
const errs = []; p.on("pageerror", e => errs.push(e.message.slice(0, 140)));
p.on("dialog", d => d.accept());
const api = async (path, init) => { const r = init ? await p.request.post(API + path, init) : await p.request.get(API + path); return r.status() < 300 ? r.json() : { status: r.status() }; };
const shot = n => p.screenshot({ path: `${OUT}/${n}.png`, fullPage: true });
const text = () => p.locator("body").innerText();

await p.goto(UI, { waitUntil: "networkidle" });
await p.goto(UI + "/notices/new", { waitUntil: "networkidle" });
await p.getByRole("textbox", { name: /받은 공지 원문/ }).fill("A필라테스 연남점은 12월 15일부로 운영을 종료합니다.");
await p.locator('button[aria-haspopup="listbox"]').nth(1).click(); await p.getByRole("option", { name: /공식/ }).first().click();
await p.getByRole("button", { name: "내 이용권과 대조하기" }).click();
await p.waitForURL(/\/cases\//); const caseId = p.url().split("/cases/")[1];
for (let i = 0; i < 30 && (await api(`/api/cases/${caseId}`)).status; i++) await p.waitForTimeout(400);
await p.reload({ waitUntil: "networkidle" }); await p.waitForTimeout(1200);
await shot("g1_case_entry");
await p.getByRole("button", { name: "떼돈에게 끝까지 맡기기" }).click();
await p.waitForURL(/\/goals\//); await p.waitForTimeout(1000);
const goalId = p.url().split("/goals/")[1];
let g = await api(`/api/goals/${goalId}`);
await shot("g2_goal_waiting_approval");
step("goal_created", { status: g.status, progress: g.progress, steps: g.steps.map(s => `${s.kind}:${s.status}`), ui: (await text()).match(/승인 필요|할 일 \d\/\d/g) });

// 사용자가 사건 화면에서 직접 승인 (API로 같은 동작) → 화면에서 '지금 다시 확인'
for (const d of g.approval.draft_ids) await api(`/api/drafts/${d}/approve`, { data: {} });
await p.getByRole("button", { name: "지금 다시 확인" }).click(); await p.waitForTimeout(1000);
g = await api(`/api/goals/${goalId}`);
await shot("g3_after_approval");
step("after_approval", { status: g.status, await: g.steps.find(s => s.kind === "await_approval").status, outbox: (await api("/api/outbox")).length, ui: (await text()).match(/응답 기다리는 중|모의 발송함에 저장/g) });

// 환불 예정일 → 경과 → 일부 입금 30만
await p.request.put(`${API}/api/cases/${caseId}/refund-plan`, { data: { expected_refund_on: "2027-01-10" } });
await api("/api/passes/refund-checks", { data: { as_of: "2027-02-01T09:00:00+09:00" } });
await api(`/api/cases/${caseId}/refund-check`, { data: { response: "partial", received_amount: 300000 } });
await p.getByRole("button", { name: "지금 다시 확인" }).click(); await p.waitForTimeout(1000);
g = await api(`/api/goals/${goalId}`);
await shot("g4_partial_replanned");
step("partial", { status: g.status, plan_version: g.plan_version, reason: g.replan_reasons.at(-1)?.reason, ui: (await text()).match(/일부 환불|계획이 바뀐 이유|남은 [\d,]+원/g) });

// 홈에 맡긴 일이 보이는지
await p.goto(UI, { waitUntil: "networkidle" }); await p.waitForTimeout(800);
step("home", { listed: await p.getByRole("region", { name: "떼돈이 맡은 일" }).count() });
await shot("g5_home");

// 남은 금액 전부 → 완료 / 그 전에 취소 흐름은 별도 사건으로 확인하지 않고, 완료 확인
await api(`/api/cases/${caseId}/refund-check`, { data: { response: "received" } });
await p.goto(`${UI}/goals/${goalId}`, { waitUntil: "networkidle" });
await p.getByRole("button", { name: "지금 다시 확인" }).click(); await p.waitForTimeout(1000);
g = await api(`/api/goals/${goalId}`);
await shot("g6_completed");
step("completed", { status: g.status, buttons: await p.getByRole("button", { name: "지금 다시 확인" }).count(), ui: (await text()).match(/완료|전액 환불을 확인/g) });
await p.goto(UI, { waitUntil: "networkidle" }); await p.waitForTimeout(800);
step("home_after_complete", { listed: await p.getByRole("region", { name: "떼돈이 맡은 일" }).count() });
step("page_errors", { errs });
fs.writeFileSync(`${OUT}/goal.json`, JSON.stringify(log, null, 1));
await b.close();
