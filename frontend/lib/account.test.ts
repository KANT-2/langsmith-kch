import test from "node:test";
import assert from "node:assert/strict";
import { ApiError, deleteAccount, request } from "./api.ts";

test("deleteAccount calls DELETE /api/account with credentials and returns result", async t => {
  const calls: string[] = [];
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    assert.equal(init.credentials, "include");
    assert.equal(init.method, "DELETE");
    calls.push((init.method ?? "GET") + " " + new URL(url).pathname);
    return Response.json({ deleted: true, user_id: "usr-1", sessions: 1, oauth_accounts: 1, revoke_attempted: true, tokens_revoked: true });
  });
  const out = await deleteAccount();
  assert.equal(out.deleted, true);
  assert.equal(out.user_id, "usr-1");
  assert.deepEqual(calls, ["DELETE /api/account"]);
});

test("deleteAccount surfaces 401 login_required without creating a session", async t => {
  const calls: string[] = [];
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    calls.push((init.method ?? "GET") + " " + new URL(url).pathname);
    return Response.json({ error: "login_required", detail: "로그인한 계정만 삭제할 수 있어요" }, { status: 401 });
  });
  await assert.rejects(deleteAccount(), (error: unknown) =>
    error instanceof ApiError && error.status === 401 && error.data.error === "login_required");
  assert.deepEqual(calls, ["DELETE /api/account"]);
});

test("a success response that cannot be read is a failure, not an empty object", async t => {
  t.mock.method(globalThis, "fetch", async (url: string) => new URL(url).pathname === "/api/session"
    ? Response.json({}) : new Response("{\"count\": 1, \"ite", { status: 200 }));
  await assert.rejects(request("/api/prepay/checklist"));
});
