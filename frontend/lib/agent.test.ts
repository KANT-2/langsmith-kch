import test from "node:test";
import assert from "node:assert/strict";
import { BLOCK_LABEL, audioSrc, confirmationScreen } from "./agent.ts";

test("change requests only point to the screen where the user acts themselves", () => {
  assert.equal(confirmationScreen("update_preference")?.href, "/settings");
  assert.equal(confirmationScreen("create_pass")?.href, "/register");
  assert.equal(confirmationScreen("record_repayment")?.href, "/passes"); // /loans 목록 화면은 없어요
  assert.equal(confirmationScreen("general_change"), null);
  assert.ok(BLOCK_LABEL.payment_blocked);
});

test("builds a safe audio data url only for audio types", () => {
  assert.equal(audioSrc("audio/wav", "UklGRg=="), "data:audio/wav;base64,UklGRg==");
  assert.equal(audioSrc("text/html", "UklGRg=="), null);
  assert.equal(audioSrc("audio/wav", "<script>"), null);
  assert.equal(audioSrc(null, "x"), null);
});
