// 접혀 있거나 특정 상황에서만 나오는 기능을 실제 API(대역 모드)로 만들어 열어 보고 글자가 보이는지 확인한다.
// 사용: OUT=/tmp/shots/deep node e2e/ux-deep.mjs
import { createRequire } from "node:module";
import { mkdirSync, readFileSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");
const UI = process.env.UI_URL || "http://127.0.0.1:13106", API = process.env.API_URL || "http://127.0.0.1:18106", OUT = process.env.OUT || "/tmp/ux-deep";
for (const url of [UI, API]) if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(url)) throw new Error("로컬 주소만 허용");
mkdirSync(OUT, { recursive: true });
const day = (n) => new Date(Date.now() + 9 * 3600e3 + n * 864e5).toISOString().slice(0, 10), rows = [];
const browser = await chromium.launch({ args: ["--lang=ko-KR"], ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}) });
const client = async () => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, reducedMotion: "reduce" }); ctx.setDefaultTimeout(6000); await ctx.request.post(`${API}/api/session`); await ctx.request.patch(`${API}/api/profile`, { data: { display_name: "민지", expected_version: 0 } });
  const call = async (method, path, data) => { const r = await ctx.request.fetch(API + path, { method, data }); const j = await r.json().catch(() => null); if (r.status() >= 400) rows.push({ name: `준비 ${method} ${path}`, ok: false, detail: `${r.status()} ${JSON.stringify(j).slice(0, 200)}` }); return j; };
  const notice = async (body, extra = {}) => { const n = await call("POST", "/api/notices", { pass_id: "pass-a", body, source_trust: "official", channel: "manual", ...extra }); for (let i = 0; i < 80; i++) { if ((await call("GET", `/api/cases/${n.case_id}`))?.decision) break; await new Promise((r) => setTimeout(r, 100)); } return n; };
  const page = await ctx.newPage();
  /** 접힌 칸을 모두 열고, 찾는 글자가 실제로 보이는지 본다. */
  const see = async (name, path, texts, act) => { try {
    await page.goto(UI + path, { waitUntil: "networkidle" }); await page.waitForTimeout(200); if (act) await act(page);
    await page.evaluate(() => document.querySelectorAll("details:not([open])").forEach((d) => { d.open = true; })); await page.waitForTimeout(900);
    const body = await page.evaluate(() => document.body.innerText), miss = texts.filter((t) => !(t instanceof RegExp ? t.test(body) : body.includes(t)));
    await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true }); rows.push({ name, ok: !miss.length, detail: miss.map(String).join(" / ") });
  } catch (e) { rows.push({ name, ok: false, detail: e.message.slice(0, 200) }); } };
  return { ctx, page, call, notice, see };
};
const CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다.";
await Promise.all([
  (async () => { const c = await client(), n = await c.notice(CLOSURE), goal = await c.call("POST", "/api/goals", { case_id: n.case_id });
    await c.see("사건_비교와분쟁경로", `/cases/${n.case_id}`, ["요청할 수 있는 곳과 금액", "해결되지 않으면 갈 수 있는 곳", "확인한 근거", "금액은 이렇게 계산했어요", "운영을 종료합니다", "할부거래법 제16조"]);
    await c.see("기록_요청서묶음", "/records", ["승인을 기다리는 요청서", "떼돈이 실제로 한 일", "맡긴 일"]);
    for (const d of await c.call("GET", `/api/cases/${n.case_id}/drafts`)) await c.call("POST", `/api/drafts/${d.draft_id}/approve`);
    await c.call("PUT", `/api/cases/${n.case_id}/refund-plan`, { expected_refund_on: day(3) }); await c.call("POST", `/api/goals/${goal.goal_id}/advance`);
    await c.call("PUT", `/api/cases/${n.case_id}/refund-plan`, { expected_refund_on: day(9) }); await c.call("POST", `/api/goals/${goal.goal_id}/advance`);
    await c.see("맡긴일_계획바뀜과도구", `/goals/${goal.goal_id}`, ["다음 계획을 바꿨어요", "바뀐 것", "맡긴 범위", "캘린더 파일로 받기", "언제 그만둘지 정해 두기", "상세 실행 기록"]);
    await c.see("맡긴일_멈춤", `/goals/${goal.goal_id}`, ["다시 시작"], async (p) => { await p.evaluate(() => document.querySelectorAll("details").forEach((d) => { d.open = true; })); await p.getByRole("button", { name: /잠시 멈추/ }).first().click(); await p.getByRole("dialog").getByRole("button", { name: /멈추|멈출/ }).last().click(); await p.waitForTimeout(700); });
    await c.see("알림_미루기", "/notifications", ["미뤄 둔 알림 1개"], async (p) => { await p.getByRole("button", { name: /7일 미루기/ }).first().click(); await p.waitForTimeout(500); });
    await c.ctx.close(); })(),
  (async () => { const c = await client(), n = await c.notice(CLOSURE), at = `/cases/${n.case_id}?view=drafts`;
    await c.ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: UI });
    // 승인 기간 만료: 24시간을 기다릴 수 없어 승인 응답만 계약 §15.1의 409로 바꾸고, 다시 확인(reverify)은 성공 응답을 흉내 낸다.
    const drafts = await c.call("GET", `/api/cases/${n.case_id}/drafts`);
    const cors = { "access-control-allow-origin": UI, "access-control-allow-credentials": "true" };
    await c.page.route("**/api/drafts/*/approve", (r) => r.request().method() === "OPTIONS" ? r.continue() : r.fulfill({ status: 409, headers: cors, json: { error: "approval_expired", detail: "만료" } }));
    await c.page.route("**/api/drafts/*/reverify", (r) => r.request().method() === "OPTIONS" ? r.continue() : r.fulfill({ status: 201, headers: cors, json: { ...drafts[0], draft_id: "again-1", supersedes_draft_id: drafts[0].draft_id } }));
    const approve = async (p) => { await p.getByRole("button", { name: "내용 확인했어요" }).first().click(); await p.getByRole("button", { name: "승인하고 모의 저장" }).click(); };
    await c.see("승인기간지남", at, ["24시간이 지났어요", "지금 자료로 다시 확인하기"], async (p) => { await approve(p); await p.getByText("24시간이 지났어요").waitFor(); });
    await c.see("승인기간지남_다시확인", at, ["지금 자료로 다시 확인했어요"], async (p) => { await approve(p); await p.getByRole("button", { name: "지금 자료로 다시 확인하기" }).click(); await p.getByText("지금 자료로 다시 확인했어요").waitFor(); });
    await c.page.unroute("**/api/drafts/*/approve"); await c.page.unroute("**/api/drafts/*/reverify");
    let copied = "";
    await c.see("승인후_복사해서직접내기", at, ["복사했어요", "이렇게 직접 내요"], async (p) => { await approve(p); await p.getByRole("button", { name: "글 복사하기" }).first().click(); await p.getByText("복사했어요").waitFor(); copied = await p.evaluate(() => navigator.clipboard.readText()); });
    rows.push({ name: "복사한 글이 승인한 글과 같음", ok: drafts.some((d) => d.body === copied), detail: copied.slice(0, 40) });
    await c.call("POST", "/api/passes", { business: { name: "C헬스", branch: "합정점" }, contract: { product_name: "20회 PT", signed_on: day(-60), total_sessions: 20, price: 1000000, expires_on: day(20) }, payment: { method: "card_lump_sum", amount: 1000000, paid_on: day(-60) }, usage: { used_sessions: 6 } });
    await c.see("약속_먼저쓸이용권", "/passes", ["어떤 이용권부터 쓸까요?", "부터 챙기면 좋아요", "다 못 쓸 것 같다면", "C헬스 합정점"]);
    await c.see("이용권_제안그만", "/passes/pass-a", ["더 권하지 않는 제안 1개"], async (p) => { await p.locator("details.fold > summary", { hasText: "이런 건 확인해 보셨나요?" }).click(); await p.getByRole("button", { name: /^그만 권하기/ }).first().click(); await p.getByRole("button", { name: "그만 권하기", exact: true }).click(); await p.getByText("더 권하지 않는 제안").waitFor(); });
    const [file] = await Promise.all([c.page.waitForEvent("download", { timeout: 20000 }), (async () => { await c.page.goto(`${UI}/records`, { waitUntil: "networkidle" }); await c.page.locator("details.fold > summary", { hasText: "이번 달 돈 정리" }).click(); await c.page.getByRole("button", { name: "PDF로 내려받기" }).click(); })()]);
    rows.push({ name: "이번 달 돈 정리 PDF", ok: readFileSync(await file.path()).subarray(0, 5).toString() === "%PDF-", detail: file.suggestedFilename() });
    await c.ctx.close(); })(),
  (async () => { const c = await client(), n = await c.notice(CLOSURE), src = (await c.call("GET", `/api/cases/${n.case_id}`)).notice_id;
    const m = await c.notice("정정합니다. A필라테스 연남점은 폐업하지 않고 B필라테스가 이용권을 이어받아 계속 운영합니다.", { corrects_notice_id: src });
    await c.see("사건_정정영향", `/cases/${m.case_id}`, ["정정으로 바뀐 것"]); await c.see("사건_이전사건", `/cases/${n.case_id}`, ["최신 사건 확인하기"]);
    await c.see("이용권_출처별소식", "/passes/pass-a", ["계약서", "남은 32회, 어떻게 할까요?", "만료 전에 다 쓸 수 있을까요?", /공식/, "업체 위치·전화 찾기"]);
    await c.see("홈_주간일정", "/", ["이번 주 일정"], async (p) => { const b = p.getByRole("button", { name: /이번 주|다음 확인/ }).first(); if (await b.count()) await b.click(); });
    await c.ctx.close(); })(),
  (async () => { const c = await client(), id = (await c.call("POST", "/api/loans", { counterparty_ref: "친구 B", principal: 1000000, due_on: "2027-01-25", interest_kind: "none_explicit", interest_basis: "메신저 무이자 약속", funded: true })).loan.loan_id;
    await c.call("PUT", `/api/loans/${id}/preference`, { reminder: "d3", tone: "warm", goal: "flexible" });
    await c.see("빌려준돈_펼침", `/loans/${id}`, ["어떤 말투로 쓸까요?", "상대가 보낸 말", "떼돈에게 끝까지 맡기기", /관계/]);
    await c.see("기억", "/memory", ["새로 기억할 것"]); await c.see("실험실", "/lab", ["같은 공지, 다른 선택"]); await c.see("기록_성과", "/records", [/떼돈이 한 일|아직 없어요|줄어든|기록/]);
    await c.see("설정_펼침", "/settings", ["떼돈 목소리", "맞춤 추천", "잠금화면", "판단 방식", "나가기"]); await c.see("계약전확인", "/register/pass?before=1", ["결제하기 전에 물어보세요."]);
    await c.ctx.close(); })(),
]);
await browser.close();
const bad = rows.filter((r) => !r.ok); console.log(JSON.stringify({ total: rows.length, passed: rows.length - bad.length, failed: bad }, null, 1)); process.exitCode = bad.length ? 1 : 0;
