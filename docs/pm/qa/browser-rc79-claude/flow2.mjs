// P0 browser checks part 2 (390px unless noted): B·C·D personalization, keyboard,
// refresh/back, session loss, refund follow-up (partial -> full) and refund calendar.
import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire("/home/claude/langsmith-kch/frontend/package.json");
const { chromium } = require("playwright-core");
const UI = "http://127.0.0.1:13106", API = "http://127.0.0.1:18106";
const OUT = process.argv[2]; fs.mkdirSync(OUT, { recursive: true });
const log = []; const step = (k, v) => { log.push({ step: k, ...v }); console.log(k, JSON.stringify(v)); };
const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox", "--no-proxy-server"] });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
ctx.setDefaultTimeout(20000);
const p = await ctx.newPage();
const errs = []; p.on("pageerror", e => errs.push(e.message.slice(0, 120)));
const api = async path => { const r = await p.request.get(API + "/api/" + path); return { status: r.status(), body: r.status() === 200 ? await r.json() : null }; };
const waitCase = async id => { for (let i = 0; i < 40; i++) { const r = await api("cases/" + id); if (r.status === 200) return r; await p.waitForTimeout(500); } return api("cases/" + id); };
const shot = n => p.screenshot({ path: `${OUT}/${n}.png`, fullPage: true });
const text = () => p.locator("body").innerText();
const CLOSE = "A필라테스 연남점은 12월 15일부로 운영을 종료합니다.";

async function submit(passLabel, sourceLabel, body = CLOSE) {
  await p.goto(UI + "/notices/new", { waitUntil: "networkidle" });
  const dds = p.locator('button[aria-haspopup="listbox"]');
  await dds.nth(0).click(); await p.getByRole("option", { name: new RegExp(passLabel) }).first().click();
  await p.getByRole("textbox", { name: /받은 공지 원문/ }).fill(body);
  await dds.nth(1).click(); await p.getByRole("option", { name: new RegExp(sourceLabel) }).first().click();
  await p.getByRole("button", { name: "내 이용권과 대조하기" }).click();
  await p.waitForURL(/\/cases\//); const id = p.url().split("/cases/")[1];
  const c = await waitCase(id); await p.waitForTimeout(1200); return { id, c: c.body };
}

await p.goto(UI, { waitUntil: "networkidle" });
// 1. personalization: same closure notice, four users
const ids = {};
for (const who of ["사용자 A", "사용자 B", "사용자 C", "사용자 D"]) {
  const { id, c } = await submit(who, "공식");
  const drafts = (await api(`cases/${id}/drafts`)).body || [];
  ids[who] = id;
  step("personal_" + who, { decision: c.decision, reasons: c.reasons, routes: drafts.map(d => d.route).sort(), money: c.money && { unused: c.money.unused_value, installment: c.money.remaining_installment_principal } });
  await shot("p_" + who.slice(-1));
}

// 2. keyboard on notice form
await p.goto(UI + "/notices/new", { waitUntil: "networkidle" });
const seen = [];
for (let i = 0; i < 14; i++) {
  await p.keyboard.press("Tab");
  seen.push(await p.evaluate(() => { const a = document.activeElement; const cs = getComputedStyle(a);
    return { tag: a.tagName, name: (a.getAttribute("aria-label") || a.textContent || a.getAttribute("placeholder") || "").trim().slice(0, 18),
             ring: cs.outlineStyle !== "none" && cs.outlineWidth !== "0px" || cs.boxShadow !== "none" }; }));
}
step("keyboard_tab_order", { stops: seen.map(s => `${s.tag}:${s.name}${s.ring ? "" : "(no ring)"}`) });
const dd = p.locator('button[aria-haspopup="listbox"]').nth(1);
await dd.focus(); await p.keyboard.press("Enter"); await p.waitForTimeout(200);
const opened = await p.getByRole("listbox").count();
await p.keyboard.press("ArrowDown"); await p.keyboard.press("Escape"); await p.waitForTimeout(200);
const afterEsc = { listbox: await p.getByRole("listbox").count(), focusBack: await dd.evaluate(el => el === document.activeElement) };
step("keyboard_dropdown", { openedWithEnter: opened > 0, ...afterEsc });

// 3. refresh + back on case page
await p.goto(`${UI}/cases/${ids["사용자 A"]}`, { waitUntil: "networkidle" });
await p.reload({ waitUntil: "networkidle" }); await p.waitForTimeout(1200);
const afterReload = /요청서/.test(await text());
await p.goto(UI + "/notices", { waitUntil: "networkidle" }); await p.goBack({ waitUntil: "networkidle" }); await p.waitForTimeout(1000);
step("refresh_back", { afterReload, backUrlIsCase: p.url().includes("/cases/"), backHasContent: /요청서/.test(await text()) });

// 4. refund follow-up on user A case: plan today -> check -> partial 300,000 -> received
const aid = ids["사용자 A"];
await p.goto(`${UI}/cases/${aid}/refund`, { waitUntil: "networkidle" }); await p.waitForTimeout(800);
const today = new Date(Date.now() + 9 * 3600e3 - 86400e3).toISOString().slice(0, 10); // yesterday: due day itself is not overdue (server policy)
await p.locator("#due").fill(today);
await p.getByRole("button", { name: /예정일 적기/ }).click(); await p.waitForTimeout(1200);
const chk = await p.request.post(API + "/api/passes/refund-checks", { data: {} });
step("refund_check_run", { status: chk.status() });
await p.reload({ waitUntil: "networkidle" }); await p.waitForTimeout(1000); await shot("r1_asking");
const asking = /받으셨나요/.test(await text());
let partialOk = false, fullOk = false;
if (asking) {
  await p.getByRole("button", { name: /일부/ }).first().click();
  await p.locator("#amt").fill("300000");
  await p.getByRole("button", { name: "일부 받은 금액 기록" }).click(); await p.waitForTimeout(1500); await shot("r2_partial");
  partialOk = /누적/.test(await text());
  const choice = p.locator("button.choice", { hasText: /다 받았/ });
  if (await choice.count()) {
    await choice.first().click();
    await p.getByRole("button", { name: "네, 다 받았다고 기록" }).click(); await p.waitForTimeout(1500); await shot("r3_full");
    fullOk = /해결/.test(await text());
  }
}
step("refund_followup", { asking, partialOk, fullOk, history: (await text()).match(/(일부|다 받)[^\n]{0,60}/g)?.slice(0, 4) });
await p.goto(UI + "/refunds", { waitUntil: "networkidle" }); await p.waitForTimeout(1000); await shot("r4_calendar");
step("refund_calendar", { lines: (await text()).match(/[^\n]*(만 원|받은|남은|예상)[^\n]*/g)?.slice(0, 8) });

// 5. session lost -> UI response
await p.request.delete(API + "/api/session");
await p.goto(UI + "/notices", { waitUntil: "networkidle" }); await p.waitForTimeout(1500); await shot("s1_session_lost");
step("session_lost", { text: (await text()).replace(/\s+/g, " ").slice(0, 200) });

// 6. isolation: new context cannot read A's case
const other = await browser.newContext(); const q = await other.newPage();
await q.request.post(API + "/api/session");
const leak = await q.request.get(`${API}/api/cases/${aid}`);
step("isolation", { status: leak.status() });
step("page_errors", { errs: [...new Set(errs)] });
fs.writeFileSync(`${OUT}/flow2.json`, JSON.stringify(log, null, 1));
await browser.close();
