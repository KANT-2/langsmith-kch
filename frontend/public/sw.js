/* 떼돈 웹 푸시 서비스 워커 (G04).
 * - push: 서버가 보낸 payload(notification_id·code·title·body·target)를 알림으로 표시
 * - notificationclick: 앱 창이 있으면 그 창을 열어 대상 화면으로 이동, 없으면 새 창
 * - pushsubscriptionchange: 브라우저가 구독을 갱신하면 열린 페이지에 알려 다시 등록하게 한다
 * - 잠금화면에는 기본으로 금액·이름을 숨긴다. 사용자가 설정에서 켠 경우에만 자세히 보여 준다
 * - 앱을 보고 있는 중이면 기기 알림 대신 앱 안에서만 알린다
 * 화면 캐시는 두지 않는다 (앱 화면은 Next.js가 관리).
 */
self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

function targetUrl(target) {
  if (!target || typeof target !== "object") return "/notifications";
  if (target.type === "case" && typeof target.case_id === "string") return `/cases/${encodeURIComponent(target.case_id)}`;
  if (target.type === "loan" && typeof target.loan_id === "string") return `/loans/${encodeURIComponent(target.loan_id)}`;
  if (target.type === "pass" && typeof target.pass_id === "string") return `/passes/${encodeURIComponent(target.pass_id)}`;
  if (target.type === "goal" && typeof target.goal_id === "string") return `/goals/${encodeURIComponent(target.goal_id)}`;
  if (target.type === "refund" && typeof target.case_id === "string") return `/cases/${encodeURIComponent(target.case_id)}/refund`;
  if (target.type === "draft" && typeof target.case_id === "string") return `/cases/${encodeURIComponent(target.case_id)}`;
  return "/notifications";
}

// 설정 화면(lib/push-privacy.ts)이 남긴 값. 없거나 못 읽으면 숨김이 기본이다.
async function showDetails() {
  try {
    const hit = await (await caches.open("ttedon-prefs")).match("/__push-detail");
    return hit ? (await hit.text()) === "show" : false;
  } catch {
    return false;
  }
}

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { title: "떼돈", body: event.data ? event.data.text() : "" };
  }
  const title = typeof data.title === "string" && data.title ? data.title : "떼돈";
  const url = targetUrl(data.target);
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (windows.some((c) => c.visibilityState === "visible")) {
      for (const c of windows) c.postMessage({ type: "notification", notification_id: data.notification_id || null });
      return;
    }
    const detail = await showDetails();
    await self.registration.showNotification(detail ? title : "확인할 알림이 있어요", {
      body: detail ? (typeof data.body === "string" ? data.body : "") : "떼돈을 열어 확인해 주세요.",
      icon: "/characters/E04.webp",
      badge: "/characters/E04.webp",
      tag: typeof data.notification_id === "string" ? data.notification_id : undefined,
      renotify: false,
      data: { url, notification_id: data.notification_id || null, code: data.code || null },
    });
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/notifications";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      for (const client of windows) {
        if ("focus" in client) {
          if ("navigate" in client) client.navigate(url).catch(() => {});
          return client.focus();
        }
      }
      return self.clients.openWindow(url);
    }),
  );
});

self.addEventListener("pushsubscriptionchange", (event) => {
  // 새 구독은 페이지가 API로 등록한다 (VAPID 공개키·세션 쿠키가 페이지에 있음)
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      for (const client of windows) client.postMessage({ type: "pushsubscriptionchange" });
    }),
  );
});
