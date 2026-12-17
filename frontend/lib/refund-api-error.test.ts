// 서버가 답한 오류(409 등)는 연습용 자료로 가리지 않습니다. 모듈 상태가 따로 가도록 파일을 나눴어요.
import { test } from "node:test";
import assert from "node:assert/strict";

test("a real server error is not hidden behind fixtures", async () => {
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string) => String(url).endsWith("/api/session")
    ? new Response("{}", { status: 200 })
    : new Response(JSON.stringify({ error: "stale_terms", terms_version: 2, message: "조건이 바뀌었어요." }), { status: 409 })) as typeof fetch;
  try {
    const { refundApi } = await import("./api.ts");
    await assert.rejects(refundApi.get("rf-candidate"), { status: 409 });
  } finally {
    globalThis.fetch = realFetch;
  }
});
