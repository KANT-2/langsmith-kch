import test from "node:test";
import assert from "node:assert/strict";
import { NOTICE_SOURCE_OPTIONS, isNoticeSourceTrust, noticeSourcePayload } from "./notice.ts";

test("default (unknown) notice source sends no source_trust so the server keeps HOLD policy", () => {
  const payload = noticeSourcePayload("unknown");
  assert.deepEqual(payload, { channel: "manual" });
  assert.equal("source_trust" in payload, false);
});

test("explicit source maps 1:1 to the API SourceTrust enum with channel manual", () => {
  for (const trust of ["official", "sms", "community"] as const) {
    assert.deepEqual(noticeSourcePayload(trust), { channel: "manual", source_trust: trust });
    assert.equal(isNoticeSourceTrust(trust), true);
  }
  assert.equal(isNoticeSourceTrust("email"), false);
  assert.equal(isNoticeSourceTrust(""), false);
});

test("source options cover the default plus every server SourceTrust value once", () => {
  assert.deepEqual(NOTICE_SOURCE_OPTIONS.map((o) => o.value), ["unknown", "official", "sms", "community"]);
  assert.equal(new Set(NOTICE_SOURCE_OPTIONS.map((o) => o.label)).size, NOTICE_SOURCE_OPTIONS.length);
});
