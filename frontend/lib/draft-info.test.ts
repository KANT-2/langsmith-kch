import assert from "node:assert/strict";
import { test } from "node:test";
import { fillable, letterText, sampleValue } from "./draft-info.ts";
import type { Draft } from "./types.ts";

// 12/23 배포 서버에서 실제 모델이 남긴 빈칸 문구
const LIVE = ["카드사명 및 담당 부서", "카드 승인번호", "회원 연락처", "사업자에게 요청서를 전달할 연락처 또는 주소"];

test("실제 모델이 남긴 빈칸은 모두 적을 수 있고 가상 값도 있어요", () => {
  for (const label of LIVE) { assert.ok(fillable(label), label); assert.ok(sampleValue(label), label); }
});
test("근거 부족은 적어서 채울 수 없고, 금액과 날짜는 가상 값을 만들지 않아요", () => {
  assert.ok(!fillable("검증된 근거 인용"));
  assert.equal(sampleValue("환급 금액"), "");
  assert.equal(sampleValue("카드 결제일"), "");
});
test("복사할 글에 적은 값이 들어가요", () => {
  const d = { body: "본문" } as Draft;
  assert.equal(letterText(d), "본문");
  assert.equal(letterText({ ...d, provided_info: [{ label: "회원 연락처", value: "010-0000-0000" }] } as Draft), "본문\n\n회원 연락처: 010-0000-0000");
});
