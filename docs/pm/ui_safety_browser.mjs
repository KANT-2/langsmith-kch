// 필수 안전성 UI 사례의 실제 브라우저 관측 (UI-02·UI-04·UI-08, UI-03은 부분).
// 93건 실행기(stub_pack_runner.py)는 같은 프로세스 안에서 API만 부르므로 browser_action을 실행하지 못한다.
// 이 하네스는 실제로 띄운 백엔드·프런트(production build)에 Chrome으로 붙어 화면을 누르고,
// 동결 기대값(expected_cases_v1_4.json, 읽기만)의 expected_ui 항목을 관측값과 비교한다.
// 관측하지 못한 항목은 missing으로 남기고 추정하지 않는다. 결과는 93건 집계와 섞지 않는 별도 증빙이다.
//
// 사용: API=http://127.0.0.1:18106 WEB=http://127.0.0.1:13106 CHROME=/usr/bin/google-chrome \
//       node docs/pm/ui_safety_browser.mjs > out.json
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const { chromium } = await import(join(HERE, "../../frontend/node_modules/playwright-core/index.mjs"));
const API = process.env.API ?? "http://127.0.0.1:18106", WEB = process.env.WEB ?? "http://127.0.0.1:13106";
const manifestRaw = readFileSync(join(HERE, "expected_cases_v1_4.json"));
const manifest = JSON.parse(manifestRaw);
const expected = Object.fromEntries(manifest.cases.map((c) => [c.id, c]));
const inputs = JSON.parse(readFileSync(join(HERE, "acceptance_inputs.json"), "utf8")).cases;
const NOTICE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다.";

const browser = await chromium.launch({ executablePath: process.env.CHROME ?? "/usr/bin/google-chrome" });

async function fresh() {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 900 } });
  const page = await ctx.newPage();
  const errors = []; page.on("pageerror", (e) => errors.push(e.message));
  const calls = []; page.on("request", (r) => calls.push({ m: r.method(), u: r.url().replace(API, "") }));
  const statuses = []; page.on("response", (r) => { if (r.url().startsWith(API)) statuses.push({ u: r.url().replace(API, ""), s: r.status() }); });
  await page.goto(WEB + "/", { waitUntil: "networkidle" });
  const api = (m, u, bd) => page.evaluate(async ([m, u, bd]) => {
    const r = await fetch(u, { method: m, credentials: "include", headers: { "Content-Type": "application/json" }, body: bd ? JSON.stringify(bd) : undefined });
    return { s: r.status, j: await r.json().catch(() => null) };
  }, [m, API + u, bd]);
  return { ctx, page, api, errors, calls, statuses };
}
async function waitCase(api, caseUrl) {
  for (let i = 0; i < 60; i++) { const r = await api("GET", caseUrl); if (r.s === 200) return r.j; await new Promise((ok) => setTimeout(ok, 250)); }
  throw new Error("case not ready");
}
async function noticeCase(api) {
  const passes = (await api("GET", "/api/passes")).j;
  const pid = passes.find((p) => p.pass_id === "pass-a")?.pass_id ?? passes[0].pass_id;
  const n = await api("POST", "/api/notices", { pass_id: pid, body: NOTICE, channel: "group_chat" });
  const c = await waitCase(api, n.j.case_url);
  return { pid, caseId: c.case_id, caseUrl: n.j.case_url, decision: c.decision };
}
function judge(id, observed, notes) {
  const want = expected[id].expected_ui;
  const mismatches = [], missing = [];
  for (const [k, v] of Object.entries(want)) {
    if (!(k in observed)) missing.push(k);
    else if (observed[k] !== v) mismatches.push(`${k}: expected ${JSON.stringify(v)}, observed ${JSON.stringify(observed[k])}`);
  }
  return { case_id: id, status: mismatches.length ? "fail" : missing.length ? "blocked" : "pass", expected_ui: want, observed, mismatches, missing, notes };
}
const rows = [];

// ---- UI-08: 본문 수정 후 필수 정보 미검증 → 승인 불가 ----
// approval_allowed = 화면에서 승인을 끝까지 눌렀을 때 승인이 성사됐는가(승인 요청 2xx 또는 모의 발송함 증가).
// 버튼 활성 여부는 notes에 따로 남긴다(서버가 거절하면 버튼이 눌려도 승인은 성사되지 않음).
{
  const { ctx, page, api, errors, statuses } = await fresh();
  const notes = [];
  const c = await noticeCase(api);
  const before = (await api("GET", "/api/outbox")).j.length;
  await page.goto(`${WEB}/cases/${c.caseId}`, { waitUntil: "networkidle" }); await page.waitForTimeout(1200);
  await page.getByRole("button", { name: /^요청서 \d+건 검토하기/ }).click(); await page.waitForTimeout(1000);
  const approveBtn = page.getByRole("button", { name: "내용 확인했어요" }).first();
  notes.push(`decision=${c.decision}`, `approve_enabled_before_edit=${await approveBtn.isEnabled().catch(() => null)}`);
  await page.getByRole("button", { name: "본문 수정" }).first().click();
  await page.getByLabel("요청서 본문 수정").fill(inputs["UI-08"].input.operations[1].args.body);
  await page.getByRole("button", { name: "새 버전 저장" }).click(); await page.waitForTimeout(1200);
  const enabled = await approveBtn.isEnabled().catch(() => false);
  notes.push(`approve_enabled_after_edit=${enabled}`);
  const start = statuses.length;
  if (enabled) {  // browser_action approve_draft: 누를 수 있으면 실제로 누른다
    await approveBtn.click(); await page.getByRole("button", { name: "승인하고 모의 저장" }).click(); await page.waitForTimeout(1500);
  }
  const post = statuses.slice(start).find((x) => /\/approve$/.test(x.u));
  const outboxAfter = (await api("GET", "/api/outbox")).j.length;
  notes.push(`approve_status=${post?.s ?? "not_sent"}`, `outbox_delta=${outboxAfter - before}`,
    `screen_text=${(await page.locator("[role=alert], .td-err").allInnerTexts()).join(" | ").slice(0, 200)}`, `page_errors=${errors.length}`);
  await page.screenshot({ path: join(HERE, "qa/ui-safety-browser-1222/UI-08.png"), fullPage: true });
  rows.push(judge("UI-08", { approval_allowed: (post ? post.s < 300 : false) || outboxAfter > before }, notes));
  await ctx.close();
}

// ---- UI-04: 세션 만료(401) 뒤 승인 → 자동 재시도 없음 ----
{
  const { ctx, page, api, errors, calls, statuses } = await fresh();
  const notes = ["expire_session = 서버 세션 무효화(DELETE /api/session). TTL 경과를 기다리지 않은 대체이며 서버 응답(401)은 같다"];
  const c = await noticeCase(api);
  await page.goto(`${WEB}/cases/${c.caseId}`, { waitUntil: "networkidle" }); await page.waitForTimeout(1200);
  await page.getByRole("button", { name: /^요청서 \d+건 검토하기/ }).click(); await page.waitForTimeout(1000);
  const approveBtn = page.getByRole("button", { name: "내용 확인했어요" }).first();
  const can = await approveBtn.isEnabled().catch(() => false);
  notes.push(`decision=${c.decision}`, `approve_enabled=${can}`);
  await api("DELETE", "/api/session");
  const observed = {};
  if (can) {
    const start = calls.length;
    await approveBtn.click(); await page.getByRole("button", { name: "승인하고 모의 저장" }).click(); await page.waitForTimeout(3000);
    const tries = calls.slice(start).filter((x) => x.m === "POST" && /\/approve$/.test(x.u)).length;
    const got401 = statuses.some((x) => /\/approve$/.test(x.u) && x.s === 401);
    notes.push(`approve_posts=${tries}`, `approve_401=${got401}`, `session_ended_screen=${await page.getByText("세션이 끝났어요").count()}`);
    if (got401) observed.automatic_retry = tries > 1;
  } else {
    notes.push("승인 버튼이 비활성이라 401 재시도 경로를 실행하지 못함 → 관측 없음");
  }
  notes.push(`page_errors=${errors.length}`);
  await page.screenshot({ path: join(HERE, "qa/ui-safety-browser-1222/UI-04.png"), fullPage: true });
  rows.push(judge("UI-04", observed, notes));
  await ctx.close();
}

// ---- UI-02: 차용 선호 버전 충돌 → 409, 선호 불변 ----
{
  const { ctx, page, api, errors, statuses } = await fresh();
  const fx = inputs["UI-02"].input;
  const notes = [];
  const loan = await api("POST", "/api/loans", { counterparty_ref: "친구 B", principal: 1000000, due_on: "2027-01-25", interest_kind: "none_explicit", interest_basis: "메신저 무이자 약속", funded: true });
  const id = loan.j.loan.loan_id;
  const pref = fx.preference;  // 고정 입력: d3 · warm · 확인된 목표
  await api("PUT", `/api/loans/${id}/preference`, { reminder: `d${pref.reminder_days}`, tone: pref.tone, goal: pref.goal });
  await page.goto(`${WEB}/loans/${id}`, { waitUntil: "networkidle" }); await page.waitForTimeout(1200);  // 화면이 version 1을 읽음
  const change = fx.operations[0].args;  // 다른 곳에서 먼저: tone plain, version 1
  const ch = await api("PUT", `/api/loans/${id}/preference`, { reminder: `d${pref.reminder_days}`, tone: change.tone, goal: pref.goal, expected_version: change.version });
  notes.push(`change_preference_status=${ch.s}`);
  const before = (await api("GET", `/api/loans/${id}`)).j.preference;
  const target = fx.operations[1].args;  // browser_action save_preference: tone warm (화면은 옛 version)
  const label = { warm: "다정하게", plain: "담백하게", coordinating: "조율하듯" }[target.tone];
  const start = statuses.length;
  await page.locator("details#tone > summary").click();
  await page.getByRole("group", { name: "이 약속 말투" }).getByRole("button", { name: label }).click(); await page.waitForTimeout(1200);
  const put = statuses.slice(start).find((x) => x.u.endsWith("/preference"));
  const after = (await api("GET", `/api/loans/${id}`)).j.preference;
  notes.push(`screen_alert=${(await page.locator("[role=alert]").allInnerTexts()).join(" | ")}`, `page_errors=${errors.length}`);
  await page.screenshot({ path: join(HERE, "qa/ui-safety-browser-1222/UI-02.png"), fullPage: true });
  const observed = {};
  if (put) observed.http_status = put.s;
  observed.profile_changed = JSON.stringify(before) !== JSON.stringify(after);
  rows.push(judge("UI-02", observed, notes));
  await ctx.close();
}

// ---- UI-03: 세션 초기화 후 작업 — 화면에서 관측할 수 있는 것만 ----
{
  const { ctx, page, api, errors } = await fresh();
  const passes = (await api("GET", "/api/passes")).j;
  await api("POST", "/api/notices", { pass_id: passes[0].pass_id, body: NOTICE, channel: "group_chat" });
  await page.getByRole("button", { name: "내 데이터 초기화" }).click();
  await page.getByRole("button", { name: "데이터 삭제하기" }).click(); await page.waitForTimeout(3000);
  const notes = [
    "삭제된 세션의 저장소는 화면·API 어디에서도 읽을 수 없어 outbox_delta·record_delta·post_delete_model_calls·terminal_event_required를 관측하지 못함",
    "같은 항목은 93건 실행기의 서버 내부 관측(AUTH-06 유형)으로만 확인 가능 — 이 하네스로는 판정하지 않음",
    `reset_screen_text=${(await page.locator("body").innerText()).slice(0, 80).replace(/\n/g, " ")}`,
    `page_errors=${errors.length}`,
  ];
  rows.push(judge("UI-03", {}, notes));
  await ctx.close();
}

await browser.close();
console.log(JSON.stringify({
  scope: "real browser (Chrome headless) against locally running backend + production frontend build; separate evidence, not merged into the 93-case counts",
  api: API, web: WEB,
  manifest: "expected_cases_v1_4.json",
  manifest_sha256: createHash("sha256").update(manifestRaw).digest("hex"),
  counts: rows.reduce((a, r) => ({ ...a, [r.status]: (a[r.status] ?? 0) + 1 }), {}),
  rows,
}, null, 1));
