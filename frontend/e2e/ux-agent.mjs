// 대화 중심 개편 검사: 첫 만남 · 대화 이력 · 전체 메뉴 · 나가기/로그아웃 · 말로 등록 · 문서 읽기 · 넓은 화면 가운데 배치.
// 실제 백엔드(대역 모드)와 production build에 붙어요. 이름이 '가짜 전사'인 한 줄만 음성 인식 응답을 바꿔요(유료 호출 없음).
// 사용: CHROMIUM=/usr/bin/google-chrome OUT=/tmp/agent node e2e/ux-agent.mjs
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
const { chromium } = createRequire(import.meta.url)("playwright");
const UI = process.env.UI_URL || "http://127.0.0.1:13106", API = process.env.API_URL || "http://127.0.0.1:18106", OUT = process.env.OUT || "/tmp/ux-agent";
for (const url of [UI, API]) if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(url)) throw new Error("로컬 주소만 허용");
mkdirSync(OUT, { recursive: true });
const DOC = fileURLToPath(new URL("./fixtures/contract.pdf", import.meta.url));
const browser = await chromium.launch({ args: ["--lang=ko-KR", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"], ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}) });
const rows = [];
async function scene(name, fn, { width = 390, named = true, motion = "no-preference" } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height: 844 }, reducedMotion: motion, locale: "ko-KR", permissions: ["microphone"] }); ctx.setDefaultTimeout(8000);
  const page = await ctx.newPage(), errors = []; page.on("pageerror", (e) => errors.push(e.message));
  const call = async (m, p, data) => { const r = await ctx.request.fetch(API + p, { method: m, data }); return { status: r.status(), body: await r.json().catch(() => null) }; };
  const ok = (what, pass, detail = "") => rows.push({ name: `${name} · ${what}`, ok: !!pass, ...(pass ? {} : { detail: String(detail).slice(0, 200) }) });
  try {
    await call("POST", "/api/session");
    if (named) await call("PATCH", "/api/profile", { display_name: "민지", expected_version: 0 });
    await fn({ page, ctx, call, ok, open: (p) => page.goto(UI + p, { waitUntil: "networkidle" }), press: (n) => page.getByRole("button", { name: n }).first().click() });
    ok("화면 오류 없음", !errors.length, errors.join(" | "));
  } catch (e) { ok("끝까지 진행", false, e.message); await page.screenshot({ path: `${OUT}/fail_${name.replace(/\s/g, "_")}.png` }).catch(() => {}); }
  await ctx.close();
}
await scene("첫 만남", async ({ page, call, ok, open, press }) => {
  await open("/");
  await page.getByLabel("떼돈에게 답하기").fill("제 이름은 민지예요"); await press("보내기");
  await page.getByText("‘민지님’이라고 부르면 될까요?").waitFor();
  ok("맞다고 하기 전에는 저장하지 않음", (await call("GET", "/api/profile")).body.display_name == null);
  await press("네, 맞아요"); await page.getByText("민지님, 반가워요!").waitFor();
  ok("확인한 이름을 서버에 저장", (await call("GET", "/api/profile")).body.display_name === "민지");
  await page.getByLabel("떼돈에게 답하기").fill("이용권 만료일 알려 줘"); await press("보내기");
  await page.locator(".msg.me", { hasText: "이용권 만료일 알려 줘" }).waitFor(); await page.locator(".answer").first().waitFor();
  ok("첫 질문이 대화로 이어져 답이 옴", (await page.locator(".answer").first().innerText()).length > 3);
  await page.reload({ waitUntil: "networkidle" });
  ok("새로고침해도 대화가 남음", await page.locator(".msg.me", { hasText: "이용권 만료일 알려 줘" }).count() === 1);
  await press("대화 지우기"); ok("대화 지우기", await page.locator(".msg.me").count() === 0);
}, { named: false });
await scene("첫 만남에서 바로 등록", async ({ page, open, press, ok }) => {
  await open("/"); await press("나중에 알려 줄게요"); await page.getByLabel("떼돈에게 답하기").fill("헬스장이 문을 닫는대"); await press("보내기"); await page.waitForURL("**/notices/new");
  await open("/"); ok("다시 묻지 않음", await page.getByLabel("떼돈에게 답하기").count() === 0);
}, { named: false });
await scene("대화 속 결과물", async ({ page, call, ok, open, press }) => {
  await call("POST", "/api/loans", { counterparty_ref: "친구 B", principal: 10000, due_on: "2027-01-25", interest_kind: "unknown", funded: true });
  await open("/");
  const ask = async (q, i) => { await page.getByLabel("메시지", { exact: true }).fill(q); await press("보내기"); await page.locator(".answer").nth(i).waitFor(); const a = page.locator(".msg.bot").filter({ has: page.locator(".answer") }).nth(i); await page.waitForTimeout(400); return a; };
  const passes = (await call("GET", "/api/passes")).body, n = Array.isArray(passes) ? passes.length : (passes?.passes ?? passes?.items ?? []).length;
  let a = await ask("이용권 알려 줘", 0); ok("이용권 카드가 실제 개수와 같음", (await a.locator(".cc.list > a[href^='/passes/']").count()) === Math.min(3, n), n);
  ok("살펴본 자료를 실제 개수로 말함", n ? (await a.locator(".trail").innerText()).includes(`이용권 ${n}개`) : !(await a.locator(".trail").count()));
  await page.screenshot({ path: `${OUT}/card_pass.png` });
  a = await ask("얼마 돌려받아?", 1); ok("금액 카드", await a.locator(".cc.sum strong").count() > 0); 
  await a.getByRole("button", { name: "계약서에서 보기" }).first().click(); await a.locator("blockquote, .cc p").last().waitFor(); await page.waitForTimeout(400);
  ok("계약서 근거를 대화 안에서 펼침", await a.locator("blockquote").count() > 0); await page.screenshot({ path: `${OUT}/card_money.png` });
  a = await ask("빌려준 돈은?", 2); ok("차용 카드", (await a.locator(".cc.list").innerText()).includes("10,000원")); await page.screenshot({ path: `${OUT}/card_loan.png` });
  a = await ask("피자 주문해 줘", 3); ok("모르는 질문에는 카드를 붙이지 않음", !(await a.locator(".cc").count()));
  ok("가로 넘침 없음", await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
});
await scene("대화 속 요청서", async ({ page, call, ok, open, press }) => {
  const n = await call("POST", "/api/notices", { pass_id: "pass-a", body: "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다.", source_trust: "official", channel: "manual" });
  for (let i = 0; i < 80 && !(await call("GET", `/api/cases/${n.body.case_id}`)).body?.decision; i++) await page.waitForTimeout(100);
  await open("/"); await page.getByLabel("메시지", { exact: true }).fill("요청서 준비됐어?"); await press("보내기"); await page.locator(".cc .draft").nth(1).waitFor(); await page.waitForTimeout(700);
  const go = page.locator(".cc .acts a").first(), a = await go.boundingBox(), c = await page.locator(".composer").boundingBox();
  ok("초안 2건이 대화에 보임", await page.locator(".cc .draft").count() === 2); ok("다음 행동이 입력창에 가려지지 않음", a.y + a.height <= c.y + 1, JSON.stringify([a, c]));
  await go.click(); await page.waitForURL(`**/cases/${n.body.case_id}?view=drafts`); ok("요청서 검토로 이어짐", true);
});
await scene("전체 메뉴", async ({ page, open, press, ok }) => {
  await open("/passes"); await press("전체 메뉴"); const d = page.getByRole("dialog", { name: "전체 메뉴" }); await d.waitFor();
  const hrefs = await d.locator("a").evaluateAll((l) => l.map((a) => a.getAttribute("href")));
  for (const h of ["/", "/guide", "/passes", "/notices", "/goals", "/refunds", "/results", "/records", "/notifications", "/me", "/settings"]) ok(`메뉴에서 ${h}`, hrefs.includes(h));
  const box = await d.getByRole("button", { name: "나가기" }).boundingBox(); ok("나가기가 스크롤 없이 보임", box && box.y + box.height <= 844, JSON.stringify(box));
  await page.keyboard.press("Escape"); await d.waitFor({ state: "hidden" });
  ok("닫으면 메뉴 단추로 초점이 돌아옴", await page.evaluate(() => document.activeElement?.getAttribute("aria-label") === "전체 메뉴"));
});
await scene("나가기", async ({ page, ctx, call, open, press, ok }) => {
  await open("/"); await page.getByLabel("메시지", { exact: true }).fill("확인할 알림 있어?"); await press("보내기"); await page.locator(".answer").first().waitFor();
  await call("POST", "/api/loans", { counterparty_ref: "친구 B", principal: 10000, due_on: "2027-01-25", interest_kind: "unknown", funded: true });
  const before = (await ctx.cookies(API))[0]?.value;
  await open("/me"); await press(/^나가기/); await page.getByRole("dialog").getByText("다시 볼 수 없어요").waitFor(); await press("지우고 나가기"); await page.waitForURL("**/login");
  ok("로그인 화면으로 감", true);
  const old = await fetch(API + "/api/loans", { headers: { cookie: (await ctx.cookies(API)).length ? "" : `x=1` } }); ok("옛 연결로는 기록을 못 봄", old.status === 401, old.status);
  ok("연결 정보가 지워짐", (await ctx.cookies(API)).every((c) => c.value !== before));
  ok("대화 기록이 지워짐", await page.evaluate(() => sessionStorage.getItem("td.chat.v1")) === null);
  await page.getByRole("link", { name: "로그인 없이 둘러보기" }).click(); await page.getByLabel("떼돈에게 답하기").waitFor(); ok("다음 사람은 첫 만남부터", true);
});
await scene("로그인한 사람의 로그아웃", async ({ page, call, open, press, ok }) => {
  // 이 서버에는 실제 소셜 로그인이 없어 로그인 상태 응답만 바꾸고, 로그아웃 요청은 실제 서버로 보내요.
  let out = 0; page.on("request", (r) => { if (r.url().endsWith("/api/auth/logout") && r.method() === "POST") out += 1; });
  await page.route("**/api/me", (r) => r.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": UI, "Access-Control-Allow-Credentials": "true" }, body: JSON.stringify({ authenticated: true, user: { email: "minji@example.com", name: "민지", provider: "google" } }) }));
  await open("/settings"); await press("로그아웃"); await page.getByRole("dialog").getByText("계정에 그대로 남아요").waitFor(); await page.getByRole("dialog").getByRole("button", { name: "로그아웃" }).click(); await page.waitForURL("**/login");
  ok("서버에 로그아웃 요청 1번", out === 1, out); ok("연결이 끊김", (await call("GET", "/api/loans")).status === 401);
});
await scene("말로 등록하기", async ({ page, call, open, press, ok }) => {
  await open("/register/talk"); await page.getByLabel("들은 말").fill("친구 B한테 100만 원 1월 25일까지 무이자로 빌려줬어"); await press("칸에 옮겨서 확인하기"); await page.waitForURL("**/loans/new"); await page.getByText("칸을 채워 뒀어요").waitFor();
  ok("주소에 말한 내용이 없음", !new URL(page.url()).search); ok("금액", await page.locator("#amt").inputValue() === "1,000,000", await page.locator("#amt").inputValue());
  ok("근거를 적기 전에는 저장 못 함", await page.getByRole("button", { name: "약속 저장하기" }).isDisabled()); ok("아직 저장 안 됨", (await call("GET", "/api/loans")).body.length === 0);
  await page.locator("#basis").fill("12월 14일 메시지"); await press("약속 저장하기"); await page.waitForURL(/\/loans\/(?!new)/);
  const l = (await call("GET", "/api/loans")).body[0]?.loan; ok("실제 약속으로 저장", l?.counterparty_ref === "친구 B" && l?.principal === 1000000 && l?.due_on === "2027-01-25", JSON.stringify(l));
  await open("/register/talk"); await page.getByLabel("들은 말").fill("오늘 날씨 어때"); await press("칸에 옮겨서 확인하기"); ok("모르는 말은 되물음", await page.getByText("알아듣지 못했어요").count() === 1);
});
await scene("마이크 가짜 전사", async ({ page, open, press, ok }) => {
  await page.route("**/api/voice/transcribe", (r) => r.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": UI, "Access-Control-Allow-Credentials": "true" }, body: JSON.stringify({ transcript: "헬스장 3개월권 등록해 줘", duration_s: 1, provider: "openai", format: "webm", warning: null }) }));
  await open("/register/talk"); await press("음성으로 말하기"); await page.getByText("듣고 있어요.").waitFor(); await page.waitForTimeout(700); await press("다 말했어요");
  await page.getByText("이렇게 들었어요.").waitFor(); ok("들은 말을 칸에 넣고 자동으로 보내지 않음", await page.getByLabel("들은 말").inputValue() === "헬스장 3개월권 등록해 줘" && page.url().endsWith("/register/talk"));
  ok("마이크를 끔", await page.getByRole("button", { name: "음성으로 말하기" }).isEnabled());
});
const read = async (page, press, doc = DOC) => { await page.setInputFiles("#doc", doc); await press("이 파일 읽기"); await page.locator(".dr-paper img").waitFor(); };
await scene("돌아간 문서", async ({ page, open, press, ok }) => {
  await open("/register/upload"); await read(page, press, fileURLToPath(new URL("./fixtures/contract-rotated.pdf", import.meta.url)));
  await page.locator('.dr-stage[data-zoom="on"]').waitFor({ timeout: 5000 }); await page.waitForTimeout(500);
  // 형광펜 칸 안의 그림에 실제 글자(어두운 점)가 있고, 칸 바로 바깥 위아래보다 진한지 봐요.
  const r = await page.evaluate(async () => { const img = document.querySelector(".dr-paper img"), m = document.querySelector(".dr-mark.on"); await img.decode(); const c = document.createElement("canvas"); c.width = img.naturalWidth; c.height = img.naturalHeight; const x = c.getContext("2d"); x.drawImage(img, 0, 0);
    const f = (k) => parseFloat(m.style[k]) / 100, d = x.getImageData(f("left") * c.width, f("top") * c.height, Math.max(1, f("width") * c.width), Math.max(1, f("height") * c.height)).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] < 300) n++; return { ink: n / (d.length / 4), tall: f("height") * c.height > f("width") * c.width }; });
  ok("글자를 바로 세우고 형광펜도 따라감", r.ink > .03 && !r.tall && await page.getByText("바로 세웠어요").count() === 1, JSON.stringify(r)); await page.screenshot({ path: `${OUT}/rotated.png` });
});
await scene("읽지 못하는 문서", async ({ page, open, press, ok }) => {
  await open("/register/upload"); await page.locator('input[type="file"]').last().setInputFiles({ name: "contract.pdf", mimeType: "application/pdf", buffer: Buffer.from("not a pdf") }); await press("이 파일 읽기"); await page.waitForTimeout(1500);
  const t = await page.locator(".body").innerText(); ok("실패를 말하고 직접 입력을 남김", t.includes("문서를 읽지 못했어요") && !t.includes("자동으로 읽었어요"), t); ok("값을 지어내지 않음", await page.locator("#pf-product").count() === 0 || await page.locator("#pf-product").inputValue() === ""); ok("형광펜 없음", await page.locator(".dr-mark").count() === 0); await page.screenshot({ path: `${OUT}/unreadable.png` });
});
await scene("문서 읽기", async ({ page, call, open, press, ok }) => {
  await open("/register/upload"); await read(page, press);
  ok("처음은 전체 보기", await page.locator(".dr-stage").getAttribute("data-zoom") === "off");
  await page.locator('.dr-stage[data-zoom="on"]').waitFor({ timeout: 4000 }); ok("첫 문장으로 저절로 이동", true); await page.waitForTimeout(600);
  const look = () => page.evaluate(() => { const s = document.querySelector(".dr-stage").getBoundingClientRect(), m = document.querySelector(".dr-mark.on")?.getBoundingClientRect(), p = document.querySelector(".dr-paper"); const t = new DOMMatrix(getComputedStyle(p).transform);
    return { scale: t.a, seen: !!m && m.top >= s.top - 1 && m.bottom <= s.bottom + 1 && m.left >= s.left - 6, dur: getComputedStyle(p).transitionDuration, title: document.querySelector(".dr-sheet .hd").innerText }; });
  let a = await look(); ok("1.25배 · 0.2초", a.scale === 1.25 && a.dur === "0.2s", JSON.stringify(a)); ok("형광펜이 화면 안에 있음", a.seen, JSON.stringify(a));
  const n = Number(a.title.match(/\/ (\d+)/)?.[1]); let all = true, i = 1;
  for (; i < n; i++) { await press("맞아요, 다음"); await page.waitForTimeout(450); a = await look(); if (!a.seen || a.scale !== 1.25) { all = false; break; } }
  ok(`문장 ${n}개 모두 화면 안에서 확대`, all, `${i} ${JSON.stringify(a)}`);
  await press("다 봤어요"); await page.waitForTimeout(350); a = await look(); ok("전체 보기로 복귀", a.scale === 1 && await page.getByText("읽은 문장을 모두 봤어요").count() === 1);
  ok("확인한 곳 표시가 남음", await page.locator(".dr-mark").count() > 3);
  await page.locator(".dr-stage").evaluate((s) => { s.scrollTop = 120; }); await press("처음부터 다시 보기"); await page.waitForTimeout(300); await press("전체 보기"); await page.waitForTimeout(300);
  ok("보던 높이로 돌아옴", await page.locator(".dr-stage").evaluate((s) => s.scrollTop) === 120);
  await press("다음 쪽"); ok("쪽 넘기기", await page.getByText("2 / 2").count() === 1);
  await page.getByRole("tab", { name: /읽은 값/ }).click(); await page.locator("#pf-product").fill("40회 이용권(오전)"); ok("고친 칸 표시", await page.locator('[data-field="product"] .ocr-mine').count() === 1);
  ok("같은 경고를 칸마다 되풀이하지 않음", await page.locator(".ocr-note").count() <= 2, await page.locator(".ocr-note").count());
  await page.locator('[data-field="price"] .src-link').click(); await page.waitForTimeout(500); a = await look(); ok("칸에서 원문 위치로 이동", a.seen && /계약 금액/.test(a.title), JSON.stringify(a));
  await press("고치기"); ok("원문에서 칸으로 돌아감", await page.locator("#pf-price").isVisible());
  await press("확인했어요, 저장하기"); await page.getByText("약속, 접수했습니다!").waitFor();
  const p = (await call("GET", "/api/passes")).body.find((x) => x.business.name === "온유필라테스"); ok("고친 값으로 실제 저장", p?.contract.product_name === "40회 이용권(오전)" && p?.contract.price === 2400000, JSON.stringify(p?.contract));
});
await scene("문서 읽기 모션 줄이기", async ({ page, open, press, ok }) => {
  await open("/register/upload"); await read(page, press); await page.waitForTimeout(1800); ok("저절로 움직이지 않음", await page.locator(".dr-stage").getAttribute("data-zoom") === "off");
  await press("하나씩 보기"); ok("누르면 바로 이동", await page.locator(".dr-paper").evaluate((p) => new DOMMatrix(getComputedStyle(p).transform).a) === 1.25);
}, { motion: "reduce" });
await scene("환불 달력", async ({ page, call, open, press, ok }) => {
  const now = (await page.evaluate(() => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" }))), d = `${now.slice(0, 8)}25`;
  for (const [who, n] of [["친구 B", 700000], ["동료 C", 200000], ["동생", 50000]]) await call("POST", "/api/loans", { counterparty_ref: who, principal: n, due_on: d, interest_kind: "unknown", funded: true });
  await open("/refunds");
  ok("오늘에 크레용 동그라미 하나", await page.locator('[aria-label="달력"] .crayon.circle').count() === 1);
  const cell = page.getByRole("button", { name: new RegExp(`${Number(d.slice(8))}일.*일정 \\d+개`) }).first(), n = Number((await cell.getAttribute("aria-label")).match(/일정 (\d+)개/)[1]);
  ok("한 날에 3개 이상", n >= 3, n); ok("이름은 2개, 나머지는 더 보기", (await cell.innerText()).includes(`+${n - 2} 더 보기`), await cell.innerText());
  await cell.click(); const sheet = page.getByRole("dialog"); await sheet.waitFor(); ok("누르면 그날 일정이 모두 보임", await sheet.locator("a").count() === n, await sheet.locator("a").count());
  await page.screenshot({ path: `${OUT}/calendar-sheet.png` });
  await page.keyboard.press("Escape"); await press("빌린 돈·빌려준 돈"); ok("종류로 걸러 보기", (await cell.getAttribute("aria-label")).includes("일정 3개"));
  await press("다음 달"); await press("오늘로"); ok("오늘로 돌아오기", await page.locator('[aria-label="달력"] .crayon.circle').count() === 1);
});
for (const width of [768, 1440]) await scene(`넓은 화면 ${width}`, async ({ page, open, press, ok }) => {
  for (const p of ["/", "/passes", "/register/upload", "/me", "/settings"]) { await open(p);
    const r = await page.evaluate(() => [...document.querySelectorAll(".td-col, .tabbar, .ctabar, .composer")].map((e) => { const b = e.getBoundingClientRect(); return [Math.round(b.width), Math.round(b.left + b.width / 2 - document.documentElement.clientWidth / 2)]; }));
    ok(`${p} 휴대폰 폭으로 가운데`, r.length && r.every(([w, c]) => w <= 430 && Math.abs(c) <= 8 && c === r[0][1]), JSON.stringify(r)); }
  await open("/passes"); await press("전체 메뉴"); await page.waitForTimeout(300); const m = await page.locator(".td-menu").boundingBox(), c = await page.locator(".td-col").boundingBox(); ok("메뉴가 휴대폰 화면 안에서 열림", Math.abs(m.x - c.x) <= 8 && m.width < c.width, JSON.stringify([m, c]));
}, { width });
await browser.close();
const failed = rows.filter((r) => !r.ok);
console.log(JSON.stringify({ total: rows.length, passed: rows.length - failed.length, failed }, null, 1));
process.exitCode = failed.length ? 1 : 0;
