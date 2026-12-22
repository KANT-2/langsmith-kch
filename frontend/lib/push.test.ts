import { test } from "node:test";
import assert from "node:assert/strict";
import {
  permissionLabel,
  permissionOf,
  pushSupported,
  pushUiMessage,
  pushUiState,
  subscriptionPayload,
  targetUrl,
  urlBase64ToUint8Array,
} from "./push.ts";

test("support detection needs serviceWorker, PushManager and Notification", () => {
  assert.equal(pushSupported({ navigator: {}, window: {} }), false);
  assert.equal(pushSupported({ navigator: { serviceWorker: {} }, window: { PushManager: 1, Notification: 1 } }), true);
});

test("permission labels stay honest for every state", () => {
  assert.equal(permissionOf("granted"), "granted");
  assert.equal(permissionOf("denied"), "denied");
  assert.equal(permissionOf("default"), "default");
  assert.equal(permissionOf("weird"), "unsupported");
  assert.match(permissionLabel("denied"), /차단/);
  assert.match(permissionLabel("unsupported"), /지원하지 않아요/);
});

test("ui state separates server config, permission and subscription", () => {
  assert.equal(pushUiState({ supported: false, permission: "unsupported", configured: true, subscriptionCount: 0 }), "unsupported");
  assert.equal(pushUiState({ supported: true, permission: "default", configured: false, subscriptionCount: 0 }), "server_unconfigured");
  assert.equal(pushUiState({ supported: true, permission: "denied", configured: true, subscriptionCount: 1 }), "permission_denied");
  assert.equal(pushUiState({ supported: true, permission: "granted", configured: true, subscriptionCount: 1 }), "subscribed");
  assert.equal(pushUiState({ supported: true, permission: "default", configured: true, subscriptionCount: 0 }), "ready");
  assert.match(pushUiMessage("server_unconfigured"), /알림함/);
  assert.match(pushUiMessage("subscribed"), /이 기기/);
});

test("notification targets map to the right screen", () => {
  assert.equal(targetUrl({ type: "case", case_id: "case a" }), "/cases/case%20a");
  assert.equal(targetUrl({ type: "loan", loan_id: "loan-1" }), "/loans/loan-1");
  assert.equal(targetUrl({ type: "pass", pass_id: "pass-a" }), "/passes/pass-a");
  assert.equal(targetUrl({ type: "goal", goal_id: "goal-1" }), "/goals/goal-1");
  assert.equal(targetUrl({ type: "refund", case_id: "c1" }), "/refunds?case=c1");
  assert.equal(targetUrl({ type: "unknown" }), "/notifications");
  assert.equal(targetUrl(null), "/notifications");
});

test("base64url VAPID key becomes bytes", () => {
  const bytes = urlBase64ToUint8Array("AQID-_8");
  assert.deepEqual(Array.from(bytes), [1, 2, 3, 251, 255]);
});

test("subscription payload matches the server schema", () => {
  const payload = subscriptionPayload(
    { endpoint: "https://fcm.googleapis.com/fcm/send/x", expirationTime: null, keys: { p256dh: "p", auth: "a" } },
    "UA",
  );
  assert.deepEqual(payload, {
    endpoint: "https://fcm.googleapis.com/fcm/send/x",
    expiration_time: null,
    keys: { p256dh: "p", auth: "a" },
    user_agent: "UA",
  });
  const noKeys = subscriptionPayload({ endpoint: "https://fcm.googleapis.com/fcm/send/y" });
  assert.deepEqual(noKeys.keys, { p256dh: "", auth: "" });
});
