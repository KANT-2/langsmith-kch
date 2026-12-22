// 웹 푸시(G04) 공통 도우미 — 서비스 워커 등록·구독/해제·권한 상태·알림 이동 주소.
// 네트워크·브라우저 API는 컴포넌트가 부르고, 여기서는 순수 계산만 해요(단위 테스트 가능).

export type PushPermission = "granted" | "denied" | "default" | "unsupported";
export type PushUiState = "unsupported" | "server_unconfigured" | "permission_denied" | "subscribed" | "ready";

export type PushStatusResponse = {
  configured: boolean;
  public_key: string;
  subject: string;
  subscription_count: number;
  expired_pruned: number;
  service_worker: string;
};

export type PushSubscriptionApi = {
  subscription_id: string;
  endpoint: string;
  created_at: string;
  updated_at: string;
  expiration_time?: number | null;
};

export type PushSubscriptionJson = {
  endpoint: string;
  expiration_time?: number | null;
  keys: { p256dh: string; auth: string };
  user_agent?: string | null;
};

export function pushSupported(scope: { navigator?: unknown; window?: unknown } = globalThis as unknown as { navigator?: unknown; window?: unknown }): boolean {
  const nav = scope.navigator as { serviceWorker?: unknown } | undefined;
  const win = scope.window as { PushManager?: unknown; Notification?: unknown } | undefined;
  return Boolean(nav && "serviceWorker" in nav && win && win.PushManager && win.Notification);
}

export function permissionOf(raw: string | undefined | null): PushPermission {
  if (raw === "granted" || raw === "denied") return raw;
  if (raw === "default") return "default";
  return "unsupported";
}

export function permissionLabel(p: PushPermission): string {
  if (p === "granted") return "알림 권한 허용됨";
  if (p === "denied") return "알림 권한 차단됨";
  if (p === "default") return "알림 권한을 아직 묻지 않았어요";
  return "이 브라우저는 웹 푸시를 지원하지 않아요";
}

export function pushUiState(input: {
  supported: boolean;
  permission: PushPermission;
  configured: boolean;
  subscriptionCount: number;
}): PushUiState {
  if (!input.supported) return "unsupported";
  if (!input.configured) return "server_unconfigured";
  if (input.permission === "denied") return "permission_denied";
  if (input.permission === "granted" && input.subscriptionCount > 0) return "subscribed";
  return "ready";
}

export function pushUiMessage(state: PushUiState): string {
  switch (state) {
    case "unsupported":
      return "이 브라우저에서는 웹 푸시를 쓸 수 없어요. 알림은 앱 안 알림함에 그대로 남아요.";
    case "server_unconfigured":
      return "서버에 알림 발송 키(VAPID)가 없어 지금은 앱 안 알림함으로만 알려 드려요.";
    case "permission_denied":
      return "브라우저 설정에서 이 사이트의 알림을 허용으로 바꾸면 다시 켤 수 있어요.";
    case "subscribed":
      return "이 기기로 알림을 받고 있어요. 잠금화면에는 제목과 내용이 간단히 보여요.";
    default:
      return "알림을 켜면 앱을 닫아 둬도 중요한 소식만 이 기기로 보내 드려요.";
  }
}

/** 알림 대상(target) → 앱 안에서 열 화면 주소. 모르는 대상은 알림함으로 간다. */
export function targetUrl(target: unknown): string {
  if (!target || typeof target !== "object") return "/notifications";
  const t = target as Record<string, unknown>;
  const enc = encodeURIComponent;
  if (t.type === "case" && typeof t.case_id === "string") return `/cases/${enc(t.case_id)}`;
  if (t.type === "loan" && typeof t.loan_id === "string") return `/loans/${enc(t.loan_id)}`;
  if (t.type === "pass" && typeof t.pass_id === "string") return `/passes/${enc(t.pass_id)}`;
  if (t.type === "goal" && typeof t.goal_id === "string") return `/goals/${enc(t.goal_id)}`;
  if (t.type === "refund" && typeof t.case_id === "string") return `/refunds?case=${enc(t.case_id)}`;
  if (t.type === "draft" && typeof t.case_id === "string") return `/cases/${enc(t.case_id)}`;
  return "/notifications";
}

/** VAPID 공개키(base64url) → applicationServerKey 용 바이트 배열 */
export function urlBase64ToUint8Array(base64String: string): Uint8Array<ArrayBuffer> {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
  return out;
}

/** 브라우저 PushSubscription.toJSON() → 서버 POST /api/push/subscriptions 본문 */
export function subscriptionPayload(
  json: { endpoint?: string; expirationTime?: number | null; keys?: { p256dh?: string; auth?: string } },
  userAgent?: string | null,
): PushSubscriptionJson {
  return {
    endpoint: String(json.endpoint ?? ""),
    expiration_time: json.expirationTime ?? null,
    keys: { p256dh: String(json.keys?.p256dh ?? ""), auth: String(json.keys?.auth ?? "") },
    ...(userAgent ? { user_agent: userAgent.slice(0, 512) } : {}),
  };
}
