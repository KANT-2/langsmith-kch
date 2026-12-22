// 서버에서 불러오는 화면의 공통 상태 조각 (불러오는 중 · 실패와 다시 시도).
"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, errorMessage } from "@/lib/api";

/** 불러오는 중: 화면 모양을 닮은 회색 줄(스켈레톤) + 읽어 주는 문장. 움직임 줄이기를 켜면 반짝임도 멈춰요. */
export function Loading({ children }: { children: string }) {
  return <div className="skel mt-8" role="status" aria-live="polite">
    <span className="skel-line w60" aria-hidden /><span className="skel-line w90" aria-hidden /><span className="skel-line w40" aria-hidden />
    <p className="sub">{children}</p></div>;
}

export function Failed({ message, onRetry, busy }: { message: string; onRetry?: () => void; busy?: boolean }) {
  return <div className="mt-8"><div className="td-err" role="alert">{message}</div>
    {onRetry && <button type="button" className="btn ghost sm mt-12" disabled={busy} onClick={onRetry}>다시 불러오기</button>}</div>;
}

/** 서버가 원본인 화면용: 처음·다시 시도할 때마다 서버에서 다시 읽어요. 401은 앱 틀이 세션 만료 안내로 바꿔요. */
export function useServer<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  const loader = useRef(load);
  useEffect(() => { loader.current = load; });
  useEffect(() => {
    const abort = new AbortController();
    loader.current(abort.signal).then((x) => { if (!abort.signal.aborted) { setData(x); setError(""); } })
      .catch((e) => { if (!abort.signal.aborted && !(e instanceof ApiError && e.status === 401)) setError(errorMessage(e)); });
    return () => abort.abort();
  }, [tick]);
  const reload = useCallback(() => { setError(""); setTick((n) => n + 1); }, []);
  return { data, setData, error, reload };
}

/** 버튼마다 자기 요청이 도는 동안 다시 누르지 못하게 하는 잠금. busy는 지금 돌고 있는 열쇠. */
export function useAction() {
  const [busy, setBusy] = useState<string | null>(null);
  const lock = useRef<string | null>(null);
  const run = useCallback(async (key: string, job: () => Promise<void>) => {
    if (lock.current) return;
    lock.current = key; setBusy(key);
    try { await job(); } finally { lock.current = null; setBusy(null); }
  }, []);
  return { busy, run };
}
