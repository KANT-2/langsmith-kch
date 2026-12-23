// Local synthetic fixtures only. See OPERATION.md for ports and prerequisites.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");

const web = "http://127.0.0.1:3862";
const api = "http://127.0.0.1:18662";

async function run(browser) {
  const page = await browser.newPage({ viewport: { width: 375, height: 812 }, locale: "ko-KR" });
  page.setDefaultTimeout(8000);
  const failures = [];
  page.on("pageerror", () => failures.push("browser exception"));
  page.on("response", res => { if (res.status() >= 400) failures.push(res.status()); });
  await page.route("**/*", route => {
    const req = route.request();
    const url = new URL(req.url());
    if (![web, api].includes(url.origin) ||
        (url.origin === api && !["GET","OPTIONS"].includes(req.method()) &&
         !(req.method() === "POST" && ["/api/session","/api/transfer-reviews"].includes(url.pathname)))) {
      failures.push("unexpected request");
      return route.abort();
    }
    return route.continue();
  });
  const squash = value => value.replace(/\s+/g, " ");
  const click = name => page.getByRole("button", { name, exact: true }).click();
  async function capture(name) {
    await page.evaluate(() => document.fonts.ready);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && scrollY < 5));
    await page.screenshot({ path: path.join(__dirname, "375-" + name + ".png"), fullPage: true });
  }
  async function check(name, role, situation, article, phrases) {
    const pending = page.waitForResponse(r =>
      r.url() === api + "/api/transfer-reviews" && r.request().method() === "POST");
    await click("조건 확인하기");
    const response = await pending;
    assert.equal(response.status(), 201);
    assert.equal(response.request().postDataJSON().save, false);
    const result = await response.json();
    assert.equal(result.role, role);
    assert.equal(result.situation, situation);
    assert.deepEqual(result.actions_performed, []);
    assert.equal(result.transaction_performed, false);
    assert.ok(result.legal_basis.some(ref => ref.articles.some(a => a.article_id === article)));
    assert.notEqual(result.transferability.status, "allowed_with_consent");
    if (name === "buyer") assert.equal(result.transferability.permission, null);
    if (name === "business") assert.equal(result.drafts.length, 1);
    await page.getByText("답변 수정하기").waitFor();
    await page.waitForFunction(() => window.scrollY < 5);
    await capture(name);
    // 물어볼 말은 탭으로 나뉘어 있어서 탭마다 눌러 글을 모아요.
    let text = await page.locator("body").innerText();
    const tabs = page.getByRole("group", { name: "누구에게 물어볼까요?" }).getByRole("button");
    for (let i = 0; i < await tabs.count(); i++) { await tabs.nth(i).click(); text += await page.locator("body").innerText(); }
    for (const w of [...result.warnings, result.refund_note]) assert.ok((await page.locator("body").textContent()).includes(w), name + " lost " + w);
    for (const d of result.drafts) assert.ok(squash(text).includes(squash(d.text)), name + " lost draft: " + d.text);
    for (const phrase of phrases) assert.ok(text.includes(phrase), name + " missing " + phrase);
    if (name === "business") assert.ok(!text.includes("구매자에게"));
    assert.deepEqual(failures, []);
    console.log("PASS", name);
  }
  await page.goto(web + "/passes");
  await page.getByText("이용권 양도·양수", { exact: true }).first().click();
  await page.getByText("어느 쪽이세요?").waitFor();
  await capture("entry");
  await click("다른 사람의 이용권을 넘겨받아요");
  await click("센터가 명의 변경을 거절했어요");
  await click("전부 보냈어요");
  await click("아니요");
  await click("네");
  await click("판매글만 있어요");
  await page.locator("textarea").fill("연락처 example@example.test");
  assert.ok(await page.getByRole("button",{name:"다음",exact:true}).isDisabled());
  await page.locator("textarea").fill("회원권 양도 가능. 양도 수수료 3만원");
  await click("다음");
  await page.locator("input[type=number]").fill("12");
  await click("다음");
  await page.locator("input[type=date]").fill("2027-03-31");
  await click("다음");
  await click("아직 몰라요");
  await check("buyer", "buyer", "refused", "civil:548",
    ["12회", "30,000원", "민법 제548조", "판매자에게", "이미 보낸 돈"]);
  await click("답변 수정하기");
  await page.getByRole("button",{name:/^지금 어떤 상황인가요.*고치기$/}).click();
  await click("센터에서 폐업을 공지했어요");
  for (let i = 0; i < 4; i++) await click("아직 몰라요");
  await click("아직 자료가 없어요");
  for (let i = 0; i < 3; i++) await click("아직 몰라요");
  await check("closed", "buyer", "closed", "yoga_pilates_terms:art12-p1",
    ["남은 횟수\n미확인", "제12조 제1항", "폐업", "만료일\n미확인"]);
  await page.goto(web + "/transfers?pass=pass-a");
  await click("거래 조건이나 진행 상황을 확인할래요");
  await click("아직 못 받았어요");
  await click("아니요");
  await click("네");
  await click("네");
  await check("seller", "seller", "normal", "yoga_pilates_terms:art4-p6",
    ["32회", "구매자에게", "서면으로 확인"]);
  await page.goto(web + "/transfers?pass=pass-a");
  await click("센터 운영자가 바뀌었어요");
  await check("business", "seller", "business_transfer", "sports:27-1",
    ["체육시설법 제27조", "운영자 변경", "이렇게 물어보세요"]);
  await page.goto(web + "/transfers");
  await click("내 이용권을 넘겨요");
  await click("양도 후 환불받고 싶어요");
  for (let i = 0; i < 4; i++) await click("아직 몰라요");
  await click("아직 자료가 없어요");
  for (let i = 0; i < 3; i++) await click("아직 몰라요");
  await check("refund", "seller", "refund", "dispute_criteria_sports:art4-i2",
    ["구매자에게", "남은 횟수\n미확인", "따로 정산"]);
  await page.goto(web + "/transfers?pass=pass-a");
  await click("거래 조건이나 진행 상황을 확인할래요");
  await click("일부만 받았어요");
  await click("네");
  await click("네");
  await check("balance","seller","normal","yoga_pilates_terms:art4-p6",
    ["명의는 바뀌었지만","일부 입금","구매자에게"]);
  if (await page.getByRole("button",{name:"구매자에게",exact:true}).count()) await click("구매자에게");
  assert.ok((await page.locator("body").innerText()).includes("내 계좌"));
  await page.evaluate(()=>Object.defineProperty(navigator,"clipboard",{value:undefined,configurable:true}));
  await click("구매자에게 보낼 글 복사하기");
  await page.getByText("글을 복사했어요. 대화창에 붙여 넣으면 돼요. 아직 보내지 않았어요.").waitFor();
  await click("답변 수정하기");
  await page.getByRole("button",{name:/^구매자에게 얼마를 받았나요.*고치기$/}).click();
  await click("전부 받았어요");
  await check("settled","seller","normal","yoga_pilates_terms:art4-p6",["전액 입금","자동결제"]);
  await page.goto(web + "/transfers");
  await click("다른 사람의 이용권을 넘겨받아요");
  await click("상대방과 연락이 끊겼어요");
  await click("일부만 보냈어요");
  await click("아니요");
  await click("아직 몰라요");
  await click("아직 몰라요");
  await click("아직 자료가 없어요");
  await click("횟수 제한 없는 기간권이에요");
  await page.locator("input[type=date]").fill("2027-03-31");
  await click("다음");
  await page.locator("input[type=tel]").fill("000-00-00001");
  assert.equal(await page.locator("input[type=tel]").inputValue(),"0000000001");
  await click("다음");
  await check("deposit","buyer","unreachable","yoga_pilates_terms:art4-p6",
    ["기간권","추가로 돈을 보내지","일부 입금","연습용 조회"]);
  assert.ok(!(await page.locator("body").innerText()).includes("남은 횟수\n미확인"));
  await click("답변 수정하기");
  await page.getByRole("button",{name:/^어느 쪽이세요.*고치기$/}).click();
  await click("내 이용권을 넘겨요");
  await click("센터가 닫혀 있는데 이유를 몰라요");
  for (let i=0;i<4;i++) await click("아직 몰라요");
  await click("아직 자료가 없어요");
  await click("아직 몰라요");
  assert.equal(await page.locator("input[type=date]").inputValue(),"");
  await click("아직 몰라요");
  assert.equal(await page.locator("input[type=tel]").inputValue(),"");
  await click("아직 몰라요");
  await check("interrupted","seller","interrupted","yoga_pilates_terms:art12-p1",
    ["재개일","입금\n미확인","구매자에게"]);
  await page.evaluate(()=>window.dispatchEvent(new Event("session-expired")));
  // 공통 셸이 화면을 만료 안내로 바꾸고 양도 화면을 내린다(입력·결과 폐기).
  await page.getByText("연결 시간이 지났어요").waitFor();
  assert.ok(!(await page.locator("body").innerText()).includes("이렇게 물어보세요"));
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  try { await run(browser); } finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
