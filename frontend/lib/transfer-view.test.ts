import assert from "node:assert/strict";
import test from "node:test";
import { ASK, checks, CLAUSE, dayLabel, headline, markParts, payTotal, type ViewInput } from "./transfer-view.ts";

const base: ViewInput = { role: "buyer", situation: "normal", payment_stage: "none", registered: false, next_step: "다음 할 일", warnings: ["판매글은 계약서와 다를 수 있어요. 원계약서를 확인해 주세요."],
  transferability: { label: "센터 동의와 개인 간 양도 조건을 확인해 주세요.", status: "needs_business_consent", requires_business_consent: true } };

test("강조해도 원문 글자는 그대로예요", () => {
  for (const [text, on] of [["본인 확인 후 남은 횟수와 만료일을 알려 주세요. 부담할 사람을 알려 주세요.", ASK], ["회원은 사업자의 동의를 받아 양도할 수 있으며", CLAUSE], ["강조할 것이 없는 글", ASK], ["", ASK]] as const)
    assert.equal(markParts(text, on).map((x) => x.text).join(""), text);
  assert.deepEqual(markParts("본인 확인 후 남은 횟수와 만료일을 알려 주세요.", ASK).filter((x) => x.on).map((x) => x.text), ["남은 횟수와 만료일"]);
});
test("표준약관의 동의 조건과 계약서의 양도 금지 문구를 짚어요", () => {
  const on = (s: string) => markParts(s, CLAUSE).filter((x) => x.on).map((x) => x.text);
  assert.deepEqual(on("회원은 사업자의 동의를 받아 회원자격을 제3자에게 양도할 수 있으며, 함께 양도계약서를 체결함으로써"), ["사업자의 동의를 받아", "함께 양도계약서를 체결"]);
  assert.equal(on("사업자는 휴업 또는 폐업 예정일 14일 전까지 그 사실을 회원에게 통지하여야 합니다.").length, 1);
  assert.equal(on("타인에게 양도는 불가합니다").length, 1);
  assert.deepEqual(on("양도 수수료 50,000원은 센터에 내요"), ["수수료 50,000원"]);
});
test("아직 안 보낸 양수인에게만 보내지 말라고 하고 서버 판단도 함께 보여요", () => {
  assert.equal(headline(base).title, "아직 돈을 보내지 마세요.");
  assert.ok(headline(base).notes.includes(base.transferability.label));
  for (const other of [{ role: "seller" }, { payment_stage: "full" }, { payment_stage: "unknown" }, { registered: true }, { situation: "closed" }, { transferability: { ...base.transferability, status: "allowed_with_consent" } }])
    assert.notEqual(headline({ ...base, ...other }).title, "아직 돈을 보내지 마세요.");
});
test("서버의 주의 문구는 하나도 빠지지 않아요", () => {
  const warnings = ["가", "나", "다"];
  for (const situation of ["normal", "closed", "refund", "business_transfer"]) assert.deepEqual(checks({ ...base, situation, warnings }).slice(0, 3), warnings);
  assert.deepEqual(checks({ ...base, situation: "closed", warnings }), warnings);
});
test("수수료를 모르면 더하지 않고, 모르는 금액은 만들지 않아요", () => {
  assert.deepEqual(payTotal(900000, 50000), { total: 950000, withFee: true });
  assert.deepEqual(payTotal(900000, null), { total: 900000, withFee: false });
  assert.equal(payTotal(null, 50000), null);
  assert.equal(dayLabel("2027-03-31"), "2027년 3월 31일");
});

test("요청서 형광펜은 금액과 요청하는 말만 표시하고 글자를 바꾸지 않아요", async () => {
  const { DRAFT, markParts: parts } = await import("./transfer-view.ts");
  const text = "1,600,000원의 지급 거절을 요청드립니다. 계약의 해지와 환급을 요청드립니다.";
  const out = parts(text, DRAFT);
  assert.equal(out.map((p) => p.text).join(""), text);
  assert.deepEqual(out.filter((p) => p.on).map((p) => p.text), ["1,600,000원", "지급 거절", "계약의 해지", "환급"]);
});
