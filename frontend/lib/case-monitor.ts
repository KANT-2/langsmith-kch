import type { Case, ProgressEvent } from "./types.ts";

type Stream = { addEventListener: (name: string, fn: (event: MessageEvent) => void) => void;
  close: () => void; onerror: ((event: Event) => void) | null };
type Options = {
  caseId: string;
  streamUrl: string;
  read: (signal: AbortSignal) => Promise<Case | null>;
  createStream: (url: string) => Stream;
  onStep: (event: ProgressEvent) => void;
  onReady: (value: Case) => void;
  onError: (message: string) => void;
  onFallback: () => void;
  /** 오래 걸릴 때 한 번만 불러요. 실패가 아니라 아직 확인하는 중이에요. */
  onSlow?: () => void;
  slowAfter?: number;
  /** 이 사건을 처음 연 시각(ms). 새로고침해도 처음부터 다시 세지 않아요. */
  startedAt?: number;
  delay?: number;
  maxPolls?: number;
};
export const STEPS = ["event.received", "precheck.done", "contract.read", "rules.search", "verify.done", "draft.ready"] as const;

type Marks = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const markKey = (caseId: string) => `ttedon.case-start.${caseId}`;
/** 처음 연 시각을 이 탭에 남겨요. 저장소를 못 쓰면 지금부터 세요. */
export function caseStartedAt(caseId: string, store: () => Marks = () => window.sessionStorage, now = Date.now()): number {
  try {
    const saved = Number(store().getItem(markKey(caseId)));
    if (saved > 0 && saved <= now) return saved;
    store().setItem(markKey(caseId), String(now));
  } catch { /* 저장소가 막힌 브라우저 */ }
  return now;
}
export function clearCaseStart(caseId: string, store: () => Marks = () => window.sessionStorage) {
  try { store().removeItem(markKey(caseId)); } catch { /* 저장소가 막힌 브라우저 */ }
}

/** Observe real server events. Transport failure switches once to bounded polling. */
export function monitorCase(options: Options): () => void {
  const abort = new AbortController();
  let stopped = false;
  let polling = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const slowAfter = options.slowAfter ?? 90_000;
  const waited = Math.max(0, Date.now() - (options.startedAt ?? Date.now()));
  // 이미 끝난 사건을 다시 열었을 때 안내가 스치지 않게, 결과를 읽어 올 시간은 남겨요.
  const slow = setTimeout(() => { if (!stopped) options.onSlow?.(); }, Math.max(Math.min(slowAfter, 3000), slowAfter - waited));
  let source: Stream | undefined;
  const stop = () => { stopped = true; abort.abort(); clearTimeout(timer); clearTimeout(slow); source?.close(); };
  const fail = (message: string) => { if (!stopped) { stop(); options.onError(message); } };
  const ready = (value: Case) => { if (!stopped) { stop(); options.onReady(value); } };
  const fallback = () => {
    if (stopped || polling) return;
    polling = true;
    source?.close();
    options.onFallback();
    let attempts = 0;
    const poll = async () => {
      if (stopped) return;
      try {
        const result = await options.read(abort.signal);
        if (stopped) return;
        if (result) return ready(result);
        if (++attempts >= (options.maxPolls ?? 150)) return fail("확인이 오래 걸리고 있어요. 다시 불러와 주세요.");
        timer = setTimeout(poll, options.delay ?? 2000);
      } catch { fail("사건을 불러오지 못했어요. 다시 시도해 주세요."); }
    };
    void poll();
  };
  const receive = (event: MessageEvent) => {
    if (stopped) return;
    let data: ProgressEvent;
    try { data = JSON.parse(event.data); } catch { fallback(); return; }
    if (data.case_id && data.case_id !== options.caseId) return;
    if (data.step === "case.error") { fail(data.detail || "자료 확인 중 문제가 생겼어요."); return; }
    if (data.step === "case.done") { fallback(); return; }
    if (STEPS.includes(data.step as typeof STEPS[number])) options.onStep(data);
  };
  // Existing cases load without waiting for an SSE replay.
  void options.read(abort.signal).then((result) => { if (result) ready(result); }).catch(() => fallback());
  try {
    source = options.createStream(options.streamUrl);
    [...STEPS, "case.done", "case.error"].forEach((name) => source?.addEventListener(name, receive));
    source.onerror = fallback;
  } catch { fallback(); }
  return stop;
}
