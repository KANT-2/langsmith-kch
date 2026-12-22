import test from "node:test";
import assert from "node:assert/strict";
import { activeCases, activeCasesWithFailures, isLoanCaseId, recordDetail, recordLabel } from "./inbox.ts";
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

test("home skips loan cases and survives one failed case read", async () => {
  // 빌려준 돈 사건(loancase-…)은 /api/cases 에 없으니 아예 부르지 않아요. 공지 사건 하나가 실패해도 나머지는 보여요.
  const asked: string[] = [];
  const logs = ["case-1", "loancase-9", "case-2"].map(case_id => ({ case_id, kind: "decided" } as Log));
  const result = await activeCasesWithFailures(logs, async id => {
    asked.push(id);
    if (id === "case-1") throw new Error("404");
    return { case_id: id, decision: "HOLD", supersedes_case_id: null } as Case;
  }, async () => []);
  assert.deepEqual(asked.sort(), ["case-1", "case-2"]);
  assert.deepEqual(result.cases.map(c => c.case_id), ["case-2"]);
  assert.equal(result.failed, 1);
  assert.equal(isLoanCaseId("loancase-abc"), true);
  assert.equal(isLoanCaseId("case-abc"), false);
  assert.equal(isLoanCaseId(null), false);
});

test("record labels hide decision codes", () => {
  assert.equal(recordLabel({ kind: "decided", message: "[차용 ACTION] 약속을 저장했어요" } as Log), "약속을 저장했어요");
  assert.equal(recordLabel({ kind: "decided", message: "HOLD: 확인해 주세요" } as Log), "확인해 주세요");
  const tech = { kind: "decided", message: "근거 조항 5건 확인 (card_company: 검색 상위 8에 필수 조항 2/3)" } as Log;
  assert.equal(recordLabel(tech), "법·기준에서 근거를 찾아 원문과 맞춰 봤어요");
  assert.equal(recordDetail(tech), tech.message);
  assert.equal(recordLabel({ kind: "decided", message: "Personal 미실행 (모델 키 없음)" } as Log), "내 기억과 설정을 정해진 규칙으로 확인했어요");
  assert.equal(recordDetail({ kind: "decided", message: "ACTION: 준비" } as Log), null);
  assert.equal(recordLabel({ kind: "decided", message: "H9 환불 확인: 일부만 받았어요 → 300,000원 받음" } as Log), "환불 확인 · 일부만 받았어요 · 300,000원 받음");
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

test("카드사·센터 요청서 기록은 보낼 곳을 붙여 두 번처럼 보이지 않고, 같은 기록은 한 줄만 남는다", async () => {
  const { recordRoutes, uniqueRecords } = await import("./inbox.ts");
  const at = "2026-12-22T10:00:00Z", rec = (record_id: string, kind: Log["kind"], message: string) => ({ record_id, case_id: "case-1", kind, at, message }) as Log;
  const logs = [rec("r1", "draft_ready", "draft-aa (card_company) 준비"), rec("r2", "draft_ready", "draft-bb (business) 준비"),
    rec("r3", "approved", "draft-aa 승인"), rec("r4", "approved", "draft-bb 승인"), rec("r4", "approved", "draft-bb 승인"),
    rec("r5", "decided", "근거 조항 5건 확인"), rec("r6", "decided", "근거 조항 5건 확인")];
  const routes = recordRoutes(logs);
  assert.deepEqual(uniqueRecords(logs, routes).map((r) => recordLabel(r, routes)),
    ["카드사 요청서를 준비했어요", "센터 요청서를 준비했어요", "카드사 요청서를 승인했어요", "센터 요청서를 승인했어요", "법·기준에서 근거를 찾아 원문과 맞춰 봤어요"]);
});
