import test from "node:test";
import assert from "node:assert/strict";
import { copyText, replyId, sendText, submitSteps } from "./submit.ts";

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

test("sendText: 넘김·닫음·막힘을 구분하고, 막히면 보냈다고 하지 않아요", async () => {
  const nav = globalThis.navigator as unknown as { share?: (data: { text: string }) => Promise<void> };
  const old = Object.getOwnPropertyDescriptor(nav, "share");
  const share = (f: (data: { text: string }) => Promise<void>) => Object.defineProperty(nav, "share", { value: f, configurable: true });
  const fail = (name: string) => async () => { throw Object.assign(new Error(name), { name }); };
  try {
    let sent = "";
    share(async (d) => { sent = d.text; });
    assert.equal(await sendText("보낼 글"), "shared");
    assert.equal(sent, "보낼 글");
    share(fail("AbortError"));
    assert.equal(await sendText("보낼 글"), "closed");
    share(fail("NotAllowedError"));
    assert.equal(await sendText("보낼 글"), "blocked");
  } finally { if (old) Object.defineProperty(nav, "share", old); else delete nav.share; }
});
