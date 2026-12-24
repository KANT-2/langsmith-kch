import test from "node:test";
import assert from "node:assert/strict";
import { pickName, urgentIntent } from "./first-meet.ts";

test("첫 만남에서 급한 일을 이름으로 오해하지 않는다", () => {
  assert.equal(urgentIntent("필라테스가 문 닫는대"), "notice");
  assert.equal(urgentIntent("필라테스가 문 닫는대. 어떡해?"), "notice");
  assert.equal(urgentIntent("동기한테 100만 원 빌려줬어"), "loan");
  assert.equal(urgentIntent("남은 할부 얼마야?"), "ask");
  assert.equal(urgentIntent("센터가 문 닫으면 얼마 돌려받아?"), "ask");
});
test("이름은 그대로 이름으로 본다", () => {
  for (const s of ["민지라고 불러 줘", "공지영", "제 이름은 돈나예요", "민지?", "한언제"]) assert.equal(urgentIntent(s), null);
  assert.equal(pickName("민지라고 불러 줘"), "민지");
});
