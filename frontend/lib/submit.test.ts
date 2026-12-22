import test from "node:test";
import assert from "node:assert/strict";
import { copyText, replyId, submitSteps } from "./submit.ts";

test("submitSteps: every route tells where to send and to keep proof", () => {
  for (const r of ["business", "card_company", "consumer_agency", "successor", "guarantor"] as const) {
    const s = submitSteps(r);
    assert.ok(s.length >= 2);
    assert.match(s.at(-1)!, /화면을 남겨/);
  }
  assert.match(submitSteps("consumer_agency")[0], /1372/);
});

test("replyId: same reply gets the same id, a different reply does not", () => {
  assert.equal(replyId("30만 원만  드릴게요"), replyId(" 30만 원만 드릴게요 "));
  assert.notEqual(replyId("30만 원만 드릴게요"), replyId("40만 원만 드릴게요"));
});

test("copyText: a blocked clipboard is reported, not hidden", async () => {
  assert.equal(await copyText("글"), false);
});
