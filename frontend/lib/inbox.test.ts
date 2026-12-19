import test from "node:test";
import assert from "node:assert/strict";
import { activeCases, recordLabel } from "./inbox.ts";
import type { Case, Draft, Record as Log } from "./types.ts";
import { api, deleteSession } from "./api.ts";

test("home hides quiet, replaced and resolved cases; keeps pending drafts and holds", async () => {
  const data = ["HOLD","ACTION","SILENT","ACTION","HOLD"].map((decision, i) =>
    ({decision, case_id: String(i), supersedes_case_id: i === 1 ? "0" : null} as Case));
  const logs = data.map(c => ({case_id:c.case_id,kind:"decided"} as Log));
  const result = await activeCases(logs, async id => data[Number(id)],
    async id => [{status:id === "3" ? "mock_sent" : "pending_approval"} as Draft]);
  assert.deepEqual(result.map(c => c.case_id), ["4","1"]);
  assert.equal(recordLabel({kind:"decided",message:"ACTION: 준비"} as Log), "준비");
});

test("parallel reads share one session, expired approval is not replayed, DELETE supports 204", async t => {
  const calls: string[] = [];
  t.mock.method(globalThis, "fetch", async (url:string, init:RequestInit) => {
    assert.equal(init.credentials,"include");
    calls.push((init.method ?? "GET")+" "+new URL(url).pathname);
    if(init.method==="DELETE") return new Response(null, {status:204});
    return Response.json([], {status:url.endsWith("/approve") ? 401 : 200});
  });
  await Promise.all([api.records(),api.passes()]);
  await assert.rejects(api.act("d","approve"), {status:401});
  await api.records();
  await deleteSession();
  assert.deepEqual(calls,["POST /api/session","GET /api/records","GET /api/passes",
    "POST /api/drafts/d/approve","POST /api/session","GET /api/records","DELETE /api/session"]);
});
