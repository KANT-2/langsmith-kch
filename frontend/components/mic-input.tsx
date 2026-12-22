"use client";
// 한 번 말하고 글로 받는 마이크 단추 (온보딩 · 말로 등록하기).
// 누를 때만 마이크를 켜고, 끝나거나 화면을 떠나면 바로 꺼요. 들은 말은 부모가 입력칸에 넣어 사용자가 확인해요.
// 서버 인식(POST /api/voice/transcribe)을 먼저 쓰고, 서버 인식이 없으면 브라우저 음성 인식으로 바꿔요. 둘 다 없으면 글로 안내해요.
import { useEffect, useRef, useState } from "react";
import { TdIcon } from "@/components/td/icon";
import { wave } from "@/lib/api";
import { listenOnce, recognitionCtor } from "@/lib/browser-voice";
import { MAX_RECORD_S, TRANSCRIPT_NOTE, clock, formatFromMime, micErrorMessage, pickRecordingFormat, recordingBlocker, sttErrorMessage, transcriptOutcome } from "@/lib/voice";

export type MicState = "idle" | "asking" | "listening" | "thinking";
type Props = { onText: (text: string) => void; onState?: (s: MicState, note: string, seconds: number) => void; disabled?: boolean; big?: boolean };

export function MicInput({ onText, onState, disabled, big }: Props) {
  const [state, setState] = useState<MicState>("idle");
  const [note, setNote] = useState("");
  const [sec, setSec] = useState(0);
  const rec = useRef<MediaRecorder | null>(null), stream = useRef<MediaStream | null>(null), abort = useRef<AbortController | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null), gone = useRef(false), useBrowser = useRef(false), cb = useRef(onState);
  useEffect(() => { cb.current = onState; }, [onState]);
  useEffect(() => { cb.current?.(state, note, sec); }, [state, note, sec]);
  const release = () => { if (timer.current) clearInterval(timer.current); timer.current = null; stream.current?.getTracks().forEach((t) => t.stop()); stream.current = null; };
  useEffect(() => { gone.current = false; return () => { gone.current = true; abort.current?.abort(); if (rec.current?.state === "recording") rec.current.stop(); release(); }; }, []);
  const stopWith = (n: string) => { release(); setState("idle"); setNote(n); };

  async function browser() {
    setState("listening"); setNote("브라우저 음성 인식으로 듣고 있어요. 음성이 브라우저 회사 서버를 거칠 수 있어요.");
    abort.current = new AbortController();
    try {
      const t = await listenOnce({ signal: abort.current.signal });
      if (gone.current) return;
      if (t) { onText(t); stopWith("들은 말이에요. 틀린 곳은 고친 뒤 보내 주세요."); } else stopWith("말소리를 듣지 못했어요. 다시 누르거나 글로 적어 주세요.");
    } catch (e) {
      const code = e instanceof Error ? e.message : "";
      if (!gone.current) stopWith(/not-allowed/.test(code) ? "마이크 권한이 꺼져 있어요. 브라우저 설정에서 허용하거나 글로 적어 주세요." : "음성 인식이 멈췄어요. 다시 누르거나 글로 적어 주세요.");
    }
  }
  async function start() {
    if (state === "listening") { if (rec.current?.state === "recording") rec.current.stop(); else { abort.current?.abort(); stopWith("듣기를 멈췄어요."); } return; }
    if (state !== "idle") return;
    setNote(""); setSec(0);
    if (useBrowser.current) return void browser();
    const blocker = recordingBlocker({ secure: window.isSecureContext, hasMedia: !!navigator.mediaDevices?.getUserMedia, hasRecorder: typeof MediaRecorder !== "undefined" });
    const fmt = blocker ? null : pickRecordingFormat((m) => MediaRecorder.isTypeSupported(m));
    if (!fmt) { if (!blocker && recognitionCtor()) return void browser(); return stopWith(blocker ?? "이 브라우저에서는 녹음할 수 없어요. 글로 적어 주세요."); }
    setState("asking");
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (gone.current) { s.getTracks().forEach((t) => t.stop()); return; }
      stream.current = s;
      const r = new MediaRecorder(s, { mimeType: fmt.mime }), chunks: Blob[] = [];
      rec.current = r;
      r.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
      r.onstop = async () => {
        release(); if (gone.current) return;
        const f = formatFromMime(r.mimeType, fmt), blob = new Blob(chunks, { type: f.type });
        if (!blob.size) return stopWith(TRANSCRIPT_NOTE.empty);
        setState("thinking");
        try {
          const out = transcriptOutcome(await wave.transcribe(blob, `voice.${f.ext}`));
          if (gone.current) return;
          if (out.kind === "real") { onText(out.text); return stopWith("들은 말이에요. 틀린 곳은 고친 뒤 보내 주세요."); }
          if (out.kind !== "empty" && recognitionCtor()) { useBrowser.current = true; return stopWith("서버 음성 인식을 쓸 수 없어요. 한 번 더 누르면 이 브라우저의 음성 인식으로 들을게요."); }
          stopWith(TRANSCRIPT_NOTE[out.kind]);
        } catch (e) { if (!gone.current) stopWith(sttErrorMessage(e)); }
      };
      r.start(); setState("listening");
      const t0 = Date.now();
      timer.current = setInterval(() => { const n = (Date.now() - t0) / 1000; setSec(n); if (n >= MAX_RECORD_S && r.state === "recording") r.stop(); }, 250);
    } catch (e) { stopWith(micErrorMessage(e)); }
  }
  const on = state === "listening";
  return <>
    <button type="button" className={`mic ${big ? "big" : "ib"} ${on ? "on" : ""}`} disabled={disabled || state === "asking" || state === "thinking"} aria-pressed={on}
      aria-label={on ? "다 말했어요" : "음성으로 말하기"} onClick={start}><TdIcon name={on ? "check" : "mic"} /></button>
    {!onState && (on || state !== "idle" || note) && <p className="mic-note" role="status">{on ? note || `듣고 있어요 ${clock(sec)} · 다 말했으면 한 번 더 눌러 주세요` : state === "asking" ? "마이크를 켜도 될지 묻고 있어요" : state === "thinking" ? "들은 말을 글로 옮기고 있어요" : note}</p>}
  </>;
}
