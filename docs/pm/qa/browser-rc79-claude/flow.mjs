// P0 demo scenes in a real browser (390px): HOLD for unverified pasted notice, ACTION for
// selected official source (local non-production only), approve -> mock outbox 1,
// correction -> old approval blocked. Local virtual fixtures, no external send.
import { createRequire } from "node:module";
import fs from "node:fs";
import assert from "node:assert/strict";
const require = createRequire("/home/claude/langsmith-kch/frontend/package.json");
const { chromium } = require("playwright-core");
const UI = "http://127.0.0.1:13106", API = "http://127.0.0.1:18106";
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const log = [];
const step = (k, v) => { log.push({ step: k, ...v }); console.log(k, JSON.stringify(v)); };
const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox", "--no-proxy-server"] });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
ctx.setDefaultTimeout(20000);
const p = await ctx.newPage();
const errs = []; p.on("pageerror", e => errs.push(e.message));
const api = async path => { const r = await p.request.get(API + "/api/" + path); return { status: r.status(), body: r.status() === 200 ? await r.json() : null }; };
const waitCase = async id => { for (let i = 0; i < 40; i++) { const r = await api("cases/" + id); if (r.status === 200) return r; await p.waitForTimeout(500); } return api("cases/" + id); };
const shot = n => p.screenshot({ path: `${OUT}/${n}.png`, fullPage: true });

async function submitNotice(sourceLabel, body) {
  await p.goto(UI + "/notices/new", { waitUntil: "networkidle" });
  await p.getByRole("textbox", { name: /받은 공지 원문/ }).fill(body);
  const dd = p.locator('button[aria-haspopup="listbox"]').nth(1);
  await dd.click();
  await p.getByRole("option", { name: new RegExp(sourceLabel) }).first().click();
  await p.getByRole("button", { name: "내 이용권과 대조하기" }).click();
  await p.waitForURL(/\/cases\//);
  await p.waitForLoadState("networkidle");
  await p.waitForTimeout(2500);
  return p.url().split("/cases/")[1];
}

await p.goto(UI, { waitUntil: "networkidle" });
const CLOSE = "A필라테스 연남점은 12월 15일부로 운영을 종료합니다.";
// 1. unverified pasted notice -> HOLD
const holdId = await submitNotice("잘 모르겠어요", CLOSE);
let c = await waitCase(holdId);
step("hold_case", { decision: c.body?.decision, reasons: c.body?.reasons, drafts: c.body?.draft_ids?.length });
await shot("01_hold");
assert.equal(c.body.decision, "HOLD"); assert.equal(c.body.draft_ids.length, 0);
const holdText = await p.locator("body").innerText();
step("hold_ui_has_request_button", { approveVisible: /승인하고 모의 발송/.test(holdText) });

// 2. official source (local non-production) -> ACTION with drafts
const actId = await submitNotice("공식", CLOSE);
c = await waitCase(actId); await p.waitForTimeout(1500);
step("action_case", { decision: c.body?.decision, reasons: c.body?.reasons, drafts: c.body?.draft_ids?.length });
await shot("02_action");
assert.equal(c.body.decision, "ACTION");
const drafts = (await api(`cases/${actId}/drafts`)).body;
step("drafts", { routes: drafts.map(d => d.route), citations: drafts.map(d => (d.citations || []).length), status: drafts.map(d => d.status) });

// 3. try approve through UI
const before = (await api("outbox")).body.length;
const tab = p.getByRole("tab", { name: /^요청서/ });
if (await tab.count()) await tab.first().click();
await shot("03_drafts");
const review = p.getByRole("button", { name: /모의 발송/ }).first();
let approveOutcome = "no_button";
if (await review.count()) {
  await review.click(); await p.waitForTimeout(800); await shot("04_review");
  const confirm = p.getByRole("button", { name: /승인하고 모의 발송함에 저장/ }).first();
  if (await confirm.count()) { await confirm.click(); await p.waitForTimeout(1500); approveOutcome = "clicked"; }
}
const after = (await api("outbox")).body.length;
step("approve", { approveOutcome, outbox_before: before, outbox_after: after, text: (await p.locator("body").innerText()).match(/(필요|확인|보완|인용)[^\n]{0,40}/g)?.slice(0, 4) });
await shot("05_after_approve");

// 4. stale approval after correction via API on a fresh ACTION draft
const now = (await api(`cases/${actId}/drafts`)).body; step("draft_status_before_correction", { status: now.map(d => [d.route, d.status]) });
const fresh = (now.find(d => d.status === "pending_approval") || now[0]).draft_id;
const corr = await p.request.post(API + "/api/notices", { data: { pass_id: "pass-a", body: "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다.", channel: "manual", source_trust: "official", corrects_notice_id: c.body.notice_id } });
step("correction_post", { status: corr.status() });
await p.waitForTimeout(2500);
const stale = await p.request.post(`${API}/api/drafts/${fresh}/approve`);
step("stale_approve", { status: stale.status(), body: (await stale.text()).slice(0, 160), outbox: (await api("outbox")).body.length });
await p.goto(`${UI}/cases/${actId}`, { waitUntil: "networkidle" }); await p.waitForTimeout(1500); await shot("06_old_case_after_correction");
step("old_case_ui", { approveVisible: /승인하고 모의 발송/.test(await p.locator("body").innerText()), banner: (await p.locator("body").innerText()).match(/정정[^\n]{0,50}/g)?.slice(0, 3) });
step("page_errors", { errs });
fs.writeFileSync(`${OUT}/flow.json`, JSON.stringify(log, null, 1));
await browser.close();
