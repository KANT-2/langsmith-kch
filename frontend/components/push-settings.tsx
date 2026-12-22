"use client";
// G04 웹 푸시 설정 — VAPID 공개키·서비스 워커 등록·브라우저 권한·구독/해제.
// 권한 상태는 브라우저(Notification.permission), 구독 상태는 서버(GET /api/push/subscriptions)가 원본이에요.
import { pushDetailShown, setPushDetail } from "@/lib/push-privacy";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage, wave } from "@/lib/api";
import {
  permissionLabel,
  permissionOf,
  pushSupported,
  pushUiMessage,
  pushUiState,
  subscriptionPayload,
  urlBase64ToUint8Array,
  type PushPermission,
  type PushStatusResponse,
  type PushSubscriptionApi,
} from "@/lib/push";

function pushErrorText(e: unknown): string {
  if (e instanceof Error && e.name === "NotAllowedError") return "알림 권한이 허용되지 않았어요. 브라우저 설정에서 허용해 주세요.";
  if (e instanceof Error && e.name === "SecurityError") return "이 주소에서는 알림을 켤 수 없어요. https 주소에서 다시 시도해 주세요.";
  return errorMessage(e);
}

export function PushSettings() {
  const [status, setStatus] = useState<PushStatusResponse | null>(null);
  const [subs, setSubs] = useState<PushSubscriptionApi[]>([]);
  const [perm, setPerm] = useState<PushPermission>("default");
  const [supported, setSupported] = useState<boolean>(() => (typeof window === "undefined" ? true : pushSupported()));
  const [msg, setMsg] = useState("");
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const lock = useRef(false);

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const [st, ss] = await Promise.all([wave.pushStatus(signal), wave.pushSubscriptions(signal)]);
      setSupported(pushSupported());
      setPerm(typeof Notification !== "undefined" ? permissionOf(Notification.permission) : "unsupported");
      setStatus(st);
      setSubs(ss.items);
      setFail("");
      return st;
    } catch (e) {
      if (!signal?.aborted) setFail(errorMessage(e));
      return null;
    }
  }, []);

  const [hide, setHide] = useState(true);
  useEffect(() => { pushDetailShown().then((show) => setHide(!show)).catch(() => {}); }, []);
  useEffect(() => {
    const ac = new AbortController();
    wave
      .pushStatus(ac.signal)
      .then(async (st) => {
        const ss = await wave.pushSubscriptions(ac.signal);
        if (ac.signal.aborted) return;
        setSupported(pushSupported());
        setPerm(typeof Notification !== "undefined" ? permissionOf(Notification.permission) : "unsupported");
        setStatus(st);
        setSubs(ss.items);
        setFail("");
      })
      .catch((e) => {
        if (!ac.signal.aborted) setFail(errorMessage(e));
      });
    return () => ac.abort();
  }, []);

  async function registerSubscription(st: PushStatusResponse): Promise<void> {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) throw new Error("unsupported");
    const reg = await navigator.serviceWorker.register(st.service_worker || "/sw.js");
    await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    if (!sub) {
      sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(st.public_key),
      });
    }
    await wave.pushSubscribe(subscriptionPayload(sub.toJSON(), navigator.userAgent));
  }

  async function subscribe() {
    if (lock.current) return;
    lock.current = true;
    setBusy("on");
    setMsg("");
    setFail("");
    try {
      const st = await load();
      if (!st || !st.configured || !st.public_key) {
        setFail("지금 서버에서는 기기 알림을 보낼 수 없어요. 앱 안 알림함으로 알려 드릴게요.");
        return;
      }
      let permission = typeof Notification !== "undefined" ? Notification.permission : "denied";
      if (permission === "default") permission = await Notification.requestPermission();
      setPerm(permissionOf(permission));
      if (permission !== "granted") {
        setFail("알림 권한이 허용되지 않았어요. 브라우저 설정에서 이 사이트의 알림을 허용해 주세요.");
        return;
      }
      await registerSubscription(st);
      await load();
      setMsg("이 기기로 알림을 받을 준비가 됐어요.");
    } catch (e) {
      setFail(pushErrorText(e));
    } finally {
      lock.current = false;
      setBusy(null);
    }
  }

  async function unsubscribe() {
    if (lock.current) return;
    lock.current = true;
    setBusy("off");
    setMsg("");
    setFail("");
    try {
      let endpoint: string | null = null;
      try {
        const reg = await navigator.serviceWorker?.getRegistration();
        const sub = await reg?.pushManager.getSubscription();
        endpoint = sub?.endpoint ?? null;
        await sub?.unsubscribe();
      } catch {
        endpoint = null;
      }
      const targets = endpoint ? subs.filter((s) => s.endpoint === endpoint) : subs;
      for (const sub of targets) await wave.pushUnsubscribe(sub.subscription_id);
      await load();
      setMsg("이 기기의 알림을 껐어요. 앱 안 알림함에는 그대로 남아요.");
    } catch (e) {
      setFail(pushErrorText(e));
    } finally {
      lock.current = false;
      setBusy(null);
    }
  }

  if (!status && fail) {
    return (
      <div className="ev">
        <b style={{ fontSize: 15 }}>이 기기로 알림 받기</b>
        <div className="td-err mt-8" role="alert">{fail}</div>
        <button type="button" className="btn ghost sm mt-8" onClick={() => void load()}>다시 불러오기</button>
      </div>
    );
  }
  if (!status) return null;
  const state = pushUiState({
    supported,
    permission: perm,
    configured: status.configured,
    subscriptionCount: subs.length,
  });
  return (
    <div className="ev">
      <div className="row between" style={{ gap: 12, alignItems: "flex-start" }}>
        <div style={{ minWidth: 0 }}>
          <b style={{ fontSize: 15 }}>이 기기로 알림 받기</b>
          <p className="cap mt-4">{permissionLabel(perm)} · 연결된 기기 {subs.length}대</p>
        </div>
        {state === "subscribed" ? (
          <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => void unsubscribe()}>
            {busy === "off" ? "끄는 중…" : "이 기기 알림 끄기"}
          </button>
        ) : state === "ready" ? (
          <button type="button" className="btn pri sm" disabled={!!busy} onClick={() => void subscribe()}>
            {busy === "on" ? "켜는 중…" : "이 기기 알림 켜기"}
          </button>
        ) : null}
      </div>
      <p className="help mt-8">{pushUiMessage(state)}</p>
      <div className="tgl"><span className="t"><b id="lock-l">잠금화면에서 금액과 이름 숨기기</b><span>{hide ? "“확인할 알림이 있어요”라고만 보여요" : "제목과 내용이 그대로 보여요"}</span></span>
        <button type="button" role="switch" className="switch" aria-checked={hide} aria-labelledby="lock-l" onClick={() => { const show = hide; setHide(!hide); void setPushDetail(show).catch(() => setHide(hide)); }} /></div>
      {msg && <p className="cap mt-8" role="status">{msg}</p>}
      {fail && <div className="td-err mt-8" role="alert">{fail}</div>}
    </div>
  );
}
