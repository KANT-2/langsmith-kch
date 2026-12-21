import { test } from "node:test";
import assert from "node:assert/strict";
import { NOTICE_SOURCES, noticePayload, sourceTrust } from "./notice-source.ts";
import { NOTICE_SOURCE_OPTIONS, noticeSourcePayload } from "./notice.ts";

test("#76 vs current: same choice set", () => {
  assert.deepEqual(NOTICE_SOURCES.map((o) => o.value).sort(), NOTICE_SOURCE_OPTIONS.map((o) => o.value).sort());
});
test("#76 vs current: identical server payload for every choice", () => {
  for (const o of NOTICE_SOURCES) {
    const old = noticePayload("pass-a", "본문", undefined, sourceTrust(o.value));
    const cur = { pass_id: "pass-a", body: "본문", ...noticeSourcePayload(o.value as never) };
    assert.deepEqual(cur, old, o.value);
  }
});
