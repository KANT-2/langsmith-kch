import test from "node:test";
import assert from "node:assert/strict";
import { NOTICE_SOURCES, noticePayload, sourceHint, sourceTrust } from "./notice-source.ts";

test("출처를 모르면 source_trust를 보내지 않아 서버가 보류해요", () => {
  assert.equal(sourceTrust("unknown"), undefined);
  assert.deepEqual(noticePayload("pass-a", "공지", undefined, sourceTrust("unknown")), { pass_id: "pass-a", body: "공지", channel: "manual" });
});

test("고른 출처만 그대로 보내요", () => {
  for (const s of ["official", "sms", "community"] as const) {
    assert.equal(noticePayload("pass-a", "공지", undefined, sourceTrust(s)).source_trust, s);
  }
  assert.deepEqual(noticePayload("pass-a", "정정", "notice-1", "official"),
    { pass_id: "pass-a", body: "정정", channel: "manual", corrects_notice_id: "notice-1", source_trust: "official" });
});

test("선택지는 네 가지이고 기본 선택은 없어요", () => {
  assert.deepEqual(NOTICE_SOURCES.map((o) => o.value), ["official", "sms", "community", "unknown"]);
  assert.match(sourceHint(""), /골라 주세요/);
  assert.match(sourceHint("community"), /요청서를 만들지 않고/);
});
