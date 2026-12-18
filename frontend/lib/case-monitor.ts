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
  delay?: number;
  maxPolls?: number;
};
export const STEPS = ["event.received", "precheck.done", "contract.read", "rules.search", "verify.done", "draft.ready"] as const;

/** Observe real server events. Transport failure switches once to bounded polling. */
export function monitorCase(options: Options): () => void {
  const abort = new AbortController();
  let stopped = false;
  let polling = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let source: Stream | undefined;
  const stop = () => { stopped = true; abort.abort(); clearTimeout(timer); source?.close(); };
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
        if (++attempts >= (options.maxPolls ?? 60)) return fail("확인이 오래 걸리고 있어요. 다시 불러와 주세요.");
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
