// 백엔드가 없을 때만 연습용 자료로 넘어가는지 확인합니다.
import { test } from "node:test";
import assert from "node:assert/strict";

test("refundApi falls back to fixtures when the server is unreachable, and says so", async () => {
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async () => { throw new TypeError("fetch failed"); }) as typeof fetch;
  try {
    const { refundApi, refundSource } = await import("./api.ts");
    const list = await refundApi.list();
    assert.equal(refundSource(), "fixture");
    assert.ok(list.some((v) => v.refund.refund_id === "rf-candidate"));
    await assert.rejects(refundApi.get("missing"), { status: 404 });
  } finally {
    globalThis.fetch = realFetch;
  }
});
