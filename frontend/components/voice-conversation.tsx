"use client";
// 음성 5단계 연속 대화 (V5-01~06·08~14). 기술 선정(V5-07): 턴 기반 STT→Agent→TTS 자동 루프.
// Realtime은 키·비용 승인 후 후보로 남기고(docs/voice/VOICE_COMPARISON.md), 이 루프가 실패 시 복구 경로이기도 해요.
// - 마이크는 '대화 시작'을 누른 동안만. 끝내기·오류 시 트랙 정지·분석기·재생기를 모두 정리(마이크 해제)
// - 발화 감지(VAD)로 말 시작·끝을 잡고, 답을 읽는 중에 말을 시작하면 재생·스트림을 멈춰요(끼어들기)
// - 서버가 스트리밍(F04)을 지원하면 문장 델타로 받아 문장별 음성 청크를 큐로 순서대로 재생하고,
//   끊기면 after=N으로 이어받아요. 지원하지 않으면 기존 /api/agent/chat으로 내려가요.
// - 끼어들기·'말 끊기' 시 재생 중 소리를 멈추고 남은 청크는 폐기, 서버에도 취소를 알려요.
// - 승인·발송은 음성으로 하지 않아요. 바꾸는 요청은 서버가 확인 카드만 돌려주고 실행 API가 없어요
// - 화면 한도 5분·20턴·1분 무응답, 서버 한도(세션·서비스 전체)는 따로 강제 → 429면 끝내요
import { useEffect, useRef, useState } from "react";
import { Face } from "@/components/td/ui";
import { API_BASE, ApiError, errorMessage, wave, type AgentReply } from "@/lib/api";
import { audioSrc } from "@/lib/agent";
import { listenOnce, recognitionCtor, savedBrowserVoice } from "@/lib/browser-voice";
import { playSpeech, stopSpeech } from "@/lib/voice-play";
import { AudioChunkQueue, StreamError, browserPlayback, cancelVoiceStream, consumeVoiceStream, streamSupported,
  type StreamDoneEvent } from "@/lib/voice-stream";

import { encodeWavPcm16, formatFromMime, micErrorMessage, pickRecordingFormat, recordingBlocker, transcriptOutcome, TRANSCRIPT_NOTE, type RecordingFormat } from "@/lib/voice";
import { contextual, DEFAULT_VAD, LIMIT_NOTE, MAX_CONSECUTIVE_ERRORS, VOICE_FACE, VOICE_STATE_LABEL, conversationError, conversationLimit, restoreListeningAfterPlayback, rmsOf, sttFailureAction, vadInit, vadStep,
  type AgentVoiceState, type VadState } from "@/lib/voice-agent";

type Props = { onTurn: (me: string, reply: AgentReply) => void; onClose: () => void };
type Ui = { state: (s: AgentVoiceState) => void; note: (n: string) => void; heard: (t: string) => void; partial: (t: string) => void; ended: () => void; turn: (me: string, reply: AgentReply) => void };

// 마이크·분석기·녹음기·재생·스트림을 한곳에서 관리하는 엔진 (화면 렌더와 분리)
class ConversationEngine {
  private stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private tick: ReturnType<typeof setInterval> | null = null;
  private recorder: MediaRecorder | null = null;
  private chunks: Blob[] = [];
  private fmt: RecordingFormat | null = null;
  private vad: VadState = vadInit(0);
  private audio: HTMLAudioElement | null = null;
  private queue: AudioChunkQueue | null = null;
  private queueIdle: (() => void) | null = null;
  private streamAbort: AbortController | null = null;
  private streamId: string | null = null;
  private pcm: Float32Array[] = [];
  private partialAt = 0;
  private partialBusy = false;
  private partialOff = false;
  private busy = false;
  private pendingTurn: { blob: Blob; fmt: RecordingFormat } | null = null; // 끼어들기 발화가 재생 중에 끝났을 때 이어서 처리
  private startedAt = 0;
  private lastActivity = 0;
  private turns = 0;
  private errors = 0;
  private discard = false;
  private intentAbort = false; // 말 끊기·끝내기로 끊은 것과 네트워크 오류를 구분한다
  private phase: AgentVoiceState = "idle";
  private mode: "server" | "browser" = "server";
  private abort: AbortController | null = null;
  private history: { me: string; reply: string }[] = []; // 이번 대화 문맥 (기억과 분리, 서버에 저장 안 함)
  constructor(private ui: Ui) {}

  private set(s: AgentVoiceState) { this.phase = s; this.ui.state(s); }
  private isIdle() { return this.phase === "idle"; }
  private stopPlayback() { if (this.audio) { try { this.audio.pause(); this.audio.src = ""; } catch { /* ignore */ } } this.audio = null; }

  private getQueue(): AudioChunkQueue {
    if (!this.queue) {
      this.queue = new AudioChunkQueue((src) => browserPlayback(src), { onIdle: () => { const f = this.queueIdle; this.queueIdle = null; f?.(); } });
    }
    return this.queue;
  }

  /** 마이크 트랙을 실제로 정지한다 (세션 종료 후 마이크 해제). */
  private releaseMic() {
    if (this.recorder?.state === "recording") { this.discard = true; try { this.recorder.stop(); } catch { /* ignore */ } }
    this.recorder = null; this.chunks = []; this.pcm = [];
    this.stream?.getTracks().forEach((t) => { try { t.stop(); } catch { /* ignore */ } });
    this.stream = null;
    this.fmt = null;
  }

  /** 스트리밍 응답을 멈추고 남은 청크를 폐기한다. 서버에도 취소를 알린다. */
  private interruptStream() {
    this.intentAbort = true;
    this.queue?.interrupt();
    const f = this.queueIdle; this.queueIdle = null; f?.();
    this.streamAbort?.abort(); this.streamAbort = null;
    const sid = this.streamId; this.streamId = null;
    if (sid) void cancelVoiceStream(API_BASE, sid);
  }

  cleanup() {
    this.abort?.abort(); this.abort = null;
    stopSpeech();
    this.interruptStream();
    if (this.tick) clearInterval(this.tick);
    this.tick = null;
    this.releaseMic();
    void this.ctx?.close().catch(() => {}); this.ctx = null; this.analyser = null;
    this.queue?.dispose(); this.queue = null;
    this.stopPlayback();
    this.busy = false;
    this.pendingTurn = null;
  }

  private cleanupServerAudio() {
    if (this.tick) clearInterval(this.tick);
    this.tick = null;
    this.releaseMic();
    void this.ctx?.close().catch(() => {}); this.ctx = null; this.analyser = null;
    this.queue?.dispose(); this.queue = null;
    this.interruptStream();
    stopSpeech();
    this.stopPlayback();
  }

  end(message?: string) {
    this.mode = "server"; this.cleanup(); this.set("idle"); this.ui.heard(""); this.ui.partial(""); this.ui.ended(); if (message) this.ui.note(message);
  }

  /** 브라우저 음성 인식 루프: 듣기 → 답 → 말하기 → 다시 듣기. 말하는 동안은 듣지 않아요(에코 방지). */
  async startBrowser(): Promise<boolean> {
    if (!recognitionCtor()) { this.ui.note("이 브라우저는 음성 인식을 지원하지 않아요. 글로 물어봐 주세요."); return false; }
    this.mode = "browser"; this.intentAbort = false; this.startedAt = this.lastActivity = Date.now(); this.turns = 0; this.errors = 0;
    void this.browserLoop();
    return true;
  }

  private async browserLoop() {
    while (this.mode === "browser") {
      const limit = conversationLimit(this.startedAt, this.turns, this.lastActivity, Date.now());
      if (limit) return this.end(LIMIT_NOTE[limit]);
      this.set("listening"); this.ui.partial("");
      this.abort = new AbortController();
      let text = "";
      try {
        text = await listenOnce({ signal: this.abort.signal, onInterim: (t) => { this.set("hearing"); this.ui.partial(t); } });
      } catch (e) {
        const code = e instanceof Error ? e.message : "";
        return this.end(code === "not-allowed" || code === "service-not-allowed" ? "마이크 권한이 없어요. 브라우저 설정에서 허용해 주세요."
          : "음성 인식이 멈췄어요. 다시 시작하거나 글로 물어봐 주세요.");
      }
      if (this.mode !== "browser" || this.abort?.signal.aborted) return;
      this.ui.partial("");
      if (!text) continue; // 말이 없으면 다시 듣기 (1분 무응답이면 한도로 종료)
      this.lastActivity = Date.now();
      await this.answer(text);
      if (this.phase === "idle") return;
    }
  }

  private async answer(text: string) {
    this.intentAbort = false; this.ui.heard(text); this.set("thinking");
    try {
      if (streamSupported()) {
        const outcome = await this.answerStreaming(text);
        if (outcome !== "fallback") return;
      }
      await this.answerPlain(text);
    } catch (e) {
      // 말 끊기·끝내기로 직접 끊은 스트림의 AbortError는 연결 오류가 아니에요(안내·재시도 없음)
      if (this.intentAbort || this.isIdle()) { this.intentAbort = false; return; }
      const status = e instanceof StreamError ? e.status : e instanceof ApiError ? e.status : e instanceof DOMException ? null : null;
      const { note, retry } = conversationError(status);
      this.errors += 1;
      if (!retry || this.errors > MAX_CONSECUTIVE_ERRORS) return this.end(note);
      this.ui.note(note); this.set("relief");
      setTimeout(() => { if ((this.stream || this.mode === "browser") && this.phase === "relief") this.set("listening"); }, 900);
    }
  }

  /** 기존 비스트리밍 경로(스트림 미지원 브라우저·서버 구버전 fallback). */
  private async answerPlain(text: string) {
    const reply = await wave.chat(contextual(this.history, text), "voice");
    this.recordTurn(text, reply);
    if (!reply.reply || this.phase === "idle") return;
    this.set("speaking");
    const out = await playSpeech(reply.reply, reply.pending_confirmation || reply.blocked ? "careful" : "calm");
    if (out.note) this.ui.note(out.note);
    if (this.stream || this.mode === "browser") this.set(reply.pending_confirmation ? "check" : "listening");
  }

  private recordTurn(text: string, reply: AgentReply) {
    this.ui.turn(text, reply); this.turns += 1; this.errors = 0; this.lastActivity = Date.now();
    this.history = [...this.history, { me: text, reply: reply.reply ?? "" }].slice(-3);
  }

  private waitQueueIdle(signal: AbortSignal): Promise<void> {
    const q = this.getQueue();
    if (q.idle) return Promise.resolve();
    return new Promise<void>((resolve) => {
      let settled = false;
      const done = () => { if (!settled) { settled = true; resolve(); } };
      this.queueIdle = done;
      signal.addEventListener("abort", done, { once: true });
    });
  }

  /** 스트리밍: 문장 델타 + 문장별 오디오 청크 큐 재생. "streamed" | "fallback"(비스트리밍으로). */
  private async answerStreaming(text: string): Promise<"streamed" | "fallback"> {
    const ac = new AbortController(); this.streamAbort = ac;
    const queue = this.getQueue();
    let gotAudio = false;
    let doneEv: StreamDoneEvent | null = null;
    let replySoFar = "";
    try {
      const result = await consumeVoiceStream({
        baseUrl: API_BASE, message: contextual(this.history, text), channel: "voice", signal: ac.signal,
        onEvent: (ev) => {
          if (ev.event === "start") { this.streamId = ev.stream_id; }
          else if (ev.event === "text") { replySoFar += ev.text; if (this.phase === "thinking") this.set("speaking"); }
          else if (ev.event === "audio") {
            if (ev.provider === "stub" || !ev.audio_base64) return; // stub 무음은 재생하지 않는다
            const src = audioSrc(ev.content_type, ev.audio_base64);
            if (src && queue.enqueue(ev.index, src)) { gotAudio = true; this.set("speaking"); }
          } else if (ev.event === "done") { doneEv = ev; }
        },
      });
      if (result.aborted || ac.signal.aborted || (!this.stream && this.mode === "server") || this.isIdle()) return "streamed";
      if (result.errorEvent) {
        const ev = result.errorEvent;
        if (ev.status === 404 || ev.code === "stream_not_found" || ev.code === "invalid_message" || ev.code === "stream_incomplete") return "fallback";
        throw new StreamError(String(ev.code || "").includes("budget") ? 429 : 502, { error: ev.code, detail: ev.detail, retry_after_s: ev.retry_after_s });
      }
      if (!doneEv) return "fallback";
      const done = doneEv as StreamDoneEvent;
      const reply: AgentReply = {
        reply: done.reply ?? replySoFar,
        intent: done.intent ?? "overview",
        pending_confirmation: (done.pending_confirmation as AgentReply["pending_confirmation"]) ?? null,
        blocked: (done.blocked as AgentReply["blocked"]) ?? null,
        budget: (done.budget as AgentReply["budget"]) ?? { requests_used: 0, requests_limit: 0 },
      };
      this.ui.heard(text);
      this.recordTurn(text, reply);
      if (!reply.reply) { this.set("listening"); return "streamed"; }
      if (gotAudio) {
        this.set("speaking");
        await this.waitQueueIdle(ac.signal);
        this.lastActivity = Date.now();
        if (this.isIdle()) return "streamed";
        if (!this.stream && this.mode === "server") return "streamed";
        if (!restoreListeningAfterPlayback({ phase: this.phase, intentAbort: this.intentAbort })) return "streamed"; // 끼어들기·새 발화 상태를 덮지 않는다
        this.set(reply.pending_confirmation ? "check" : "listening");
        return "streamed";
      }
      // 서버 TTS가 없거나(stub) 실패한 턴: 글은 이미 받았으니 브라우저 음성/일회 재생으로 읽는다
      this.set("speaking");
      const out = await playSpeech(reply.reply, reply.pending_confirmation || reply.blocked ? "careful" : "calm");
      if (out.note) this.ui.note(out.note);
      this.lastActivity = Date.now();
      if (this.isIdle()) return "streamed";
      if (!this.stream && this.mode === "server") return "streamed";
      if (!restoreListeningAfterPlayback({ phase: this.phase, intentAbort: this.intentAbort })) return "streamed"; // 끼어들기·새 발화 상태를 덮지 않는다
      this.set(reply.pending_confirmation ? "check" : "listening");
      return "streamed";
    } finally {
      if (this.streamAbort === ac) this.streamAbort = null;
    }
  }

  /** 말하는 중 끼어들기·'말 끊기': 재생을 멈추고 남은 청크를 폐기한다. */
  interrupt() {
    const wasStreaming = !!this.streamAbort || this.phase === "speaking";
    this.interruptStream();
    stopSpeech(); this.stopPlayback();
    if (wasStreaming && (this.stream || this.mode === "browser") && this.phase === "speaking") { this.lastActivity = Date.now(); this.set("listening"); }
  }

  async start(): Promise<boolean> {
    const blocker = recordingBlocker({ secure: window.isSecureContext, hasMedia: !!navigator.mediaDevices?.getUserMedia, hasRecorder: typeof MediaRecorder !== "undefined" });
    const fmt = blocker ? null : pickRecordingFormat((m) => MediaRecorder.isTypeSupported(m));
    if (blocker || !fmt) { this.ui.note(blocker ?? "이 브라우저의 녹음 형식은 아직 못 읽어요."); return false; }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new Ctx();
      this.analyser = this.ctx.createAnalyser(); this.analyser.fftSize = 1024;
      this.ctx.createMediaStreamSource(this.stream).connect(this.analyser);
      this.fmt = fmt; this.vad = vadInit(performance.now());
      this.pcm = []; this.partialAt = 0; this.partialBusy = false; this.partialOff = false; this.intentAbort = false;
      this.startedAt = this.lastActivity = Date.now(); this.turns = 0; this.errors = 0;
      const buf = new Float32Array(new ArrayBuffer(this.analyser.fftSize * 4));
      this.tick = setInterval(() => this.onTick(buf), 50);
      this.set("listening");
      return true;
    } catch (e) { this.end(micErrorMessage(e)); return false; }
  }

  private onTick(buf: Float32Array<ArrayBuffer>) {
    if (!this.analyser) return;
    const limit = conversationLimit(this.startedAt, this.turns, this.lastActivity, Date.now());
    if (limit) return this.end(LIMIT_NOTE[limit]);
    this.analyser.getFloatTimeDomainData(buf);
    if (this.phase === "hearing" && this.recorder?.state === "recording") {
      this.pcm.push(new Float32Array(buf));
      if (performance.now() - this.partialAt >= 700) void this.sendPartial();
    }
    const playing = this.phase === "speaking";
    const [next, ev] = vadStep(this.vad, rmsOf(buf), performance.now(), DEFAULT_VAD, playing);
    this.vad = next;
    if (!ev) return;
    if (ev === "speech_start") {
      if (this.phase === "thinking") return; // 답을 만드는 중에는 새 발화를 받지 않아요
      if (playing) { this.interruptStream(); this.stopPlayback(); stopSpeech(); } // 끼어들기: 읽기·남은 청크를 멈춰요
      this.lastActivity = Date.now();
      this.beginRecording(); this.set("hearing");
    } else if (ev === "speech_too_short") {
      if (this.recorder?.state === "recording") { this.discard = true; this.recorder.stop(); }
      this.pcm = [];
      if (this.phase === "hearing") this.set("listening");
    } else if (this.recorder?.state === "recording") {
      this.discard = false; this.recorder.stop(); // speech_end · speech_max → 보내기
    }
  }

  private beginRecording() {
    if (!this.stream || !this.fmt || this.recorder?.state === "recording") return;
    const base = this.fmt;
    const rec = new MediaRecorder(this.stream, { mimeType: base.mime });
    this.recorder = rec; this.chunks = []; this.discard = false; this.pcm = []; this.partialAt = performance.now();
    rec.ondataavailable = (e) => { if (e.data.size) this.chunks.push(e.data); };
    rec.onstop = () => {
      const fmt = formatFromMime(rec.mimeType, base); const blob = new Blob(this.chunks, { type: fmt.type }); this.chunks = [];
      if (!this.discard && blob.size && this.stream) void this.turn(blob, fmt);
    };
    rec.start();
  }

  /** 발화 중 최근 8초 PCM을 로컬 STT로 보내 부분 전사 텍스트를 보여 준다 (로컬일 때만). */
  private async sendPartial() {
    if (this.partialOff || this.partialBusy || !this.pcm.length || this.mode !== "server") return;
    this.partialAt = performance.now(); this.partialBusy = true;
    const buffers = this.pcm; this.pcm = [];
    try {
      const total = buffers.reduce((n, b) => n + b.length, 0);
      const merged = new Float32Array(total); let off = 0;
      for (const b of buffers) { merged.set(b, off); off += b.length; }
      const rate = this.ctx?.sampleRate ?? 16000;
      const max = Math.floor(rate * 8);
      const part = merged.length > max ? merged.slice(merged.length - max) : merged;
      if (part.length < Math.floor(rate * 0.3)) return;
      const res = await wave.transcribePartial(encodeWavPcm16(part, rate), "partial.wav");
      if (this.phase === "hearing" && res.provider === "local" && res.transcript) this.ui.partial(res.transcript.slice(0, 120));
    } catch (e) {
      // 부분 인식은 덤이에요: 미지원(422)·세션/한도 오류면 이번 세션에서 끄고 기존 발화 단위 전사만 쓴다
      if (e instanceof ApiError && (e.status === 422 || e.status === 403 || e.status === 404 || e.status === 429 || e.status === 503)) this.partialOff = true;
    } finally { this.partialBusy = false; }
  }

  private async turn(blob: Blob, fmt: RecordingFormat) {
    if (this.busy) { this.pendingTurn = { blob, fmt }; return; } // 재생 중 끼어들기 발화 → 끝나고 처리
    this.busy = true; this.set("thinking");
    try {
      const out = transcriptOutcome(await wave.transcribe(blob, `voice.${fmt.ext}`));
      if (this.isIdle()) return; // 전사하는 동안 대화를 끝냈으면 답을 시작하지 않는다
      if (out.kind !== "real") { // 키 없는 시험 모드의 가짜 전사는 대화로 쓰지 않아요
        if (out.kind === "no_key" || out.kind === "fallback") {
          if (recognitionCtor()) { // 서버 STT가 없으면 브라우저 음성 인식으로 이어 가요
            this.cleanupServerAudio(); this.ui.note("서버 음성 인식이 없어 브라우저 음성 인식으로 바꿨어요(음성이 브라우저 서버로 전송될 수 있어요).");
            void this.startBrowser(); return;
          }
          return this.end(TRANSCRIPT_NOTE[out.kind]);
        }
        this.set("listening"); this.ui.note(TRANSCRIPT_NOTE[out.kind]); return;
      }
      await this.answer(out.text);
    } catch (e) {
      const status = e instanceof DOMException ? null : e instanceof ApiError ? e.status : null;
      const { note, retry } = conversationError(status);
      this.errors += 1;
      if (sttFailureAction(status, this.errors, !!recognitionCtor()) === "browser") {
        // 서버 STT 실패(502 재시도 2회 뒤·503) → 브라우저 음성 인식(Web Speech)으로 전환
        this.cleanupServerAudio();
        this.ui.note("서버 음성 인식이 안 돼 브라우저 음성 인식으로 바꿨어요(음성이 브라우저 서버로 전송될 수 있어요).");
        void this.startBrowser(); return;
      }
      if (!retry || this.errors > MAX_CONSECUTIVE_ERRORS) return this.end(e instanceof ApiError || e instanceof DOMException ? note : errorMessage(e));
      this.ui.note(note); this.set("relief");
      setTimeout(() => { if (this.stream && this.phase === "relief") this.set("listening"); }, 900);
    } finally {
      this.busy = false;
      const next = this.pendingTurn; this.pendingTurn = null;
      if (next && this.stream && !this.isIdle()) void this.turn(next.blob, next.fmt);
    }
  }
}

export function VoiceConversation({ onTurn, onClose }: Props) {
  const [state, setState] = useState<AgentVoiceState>("idle");
  const [active, setActive] = useState(false);
  const [note, setNote] = useState("");
  const [heard, setHeard] = useState("");
  const [partial, setPartial] = useState("");
  const engine = useRef<ConversationEngine | null>(null);
  const turnRef = useRef(onTurn);
  useEffect(() => { turnRef.current = onTurn; }, [onTurn]);
  useEffect(() => {
    // 화면 이탈(언마운트·pagehide) 시 마이크 트랙·스트림·음성 재생을 모두 멈춘다
    const onPageHide = () => { const e = engine.current; engine.current = null; e?.end("화면을 떠나 대화를 멈췄어요."); };
    window.addEventListener("pagehide", onPageHide);
    return () => { window.removeEventListener("pagehide", onPageHide); engine.current?.cleanup(); };
  }, []);

  async function start() {
    setNote(""); setHeard(""); setPartial("");
    engine.current?.cleanup();
    const e = new ConversationEngine({ state: setState, note: setNote, heard: setHeard, partial: setPartial, ended: () => setActive(false), turn: (me, reply) => turnRef.current(me, reply) });
    engine.current = e;
    const pref = savedBrowserVoice().pref;
    const ok = pref === "browser" ? await e.startBrowser() : await e.start();
    if (ok) setActive(true);
  }
  const end = (message?: string) => { engine.current?.end(message); engine.current = null; setPartial(""); };

  return <div className="card tight" role="region" aria-label="떼돈과 연속 대화" style={{ marginBottom: 8 }}>
    <div className="row" style={{ gap: 12, alignItems: "center" }}>
      <span style={{ width: 56, height: 56, flex: "none" }} className={state === "speaking" ? "bob" : ""}><Face k={VOICE_FACE[state]} /></span>
      <div style={{ flex: 1 }} aria-live="polite">
        <b style={{ fontSize: 15 }}>{active ? <><span style={{ color: "var(--red)" }} aria-hidden="true">● </span>대화 중 · 마이크 켜짐</> : "말로 이어서 대화하기"}</b>
        <p className="cap" role="status">{active ? VOICE_STATE_LABEL[state] : "시작을 누르면 말이 끝날 때마다 알아서 답해요. 승인·발송은 음성으로 하지 않아요."}</p>
        {active && state === "hearing" && partial && <p className="cap" style={{ marginTop: 2 }} aria-live="polite">듣는 중: {partial}</p>}
        {heard && active && state !== "hearing" && <p className="cap" style={{ marginTop: 2 }}>들은 말: {heard}</p>}
      </div>
    </div>
    {note && <p className="cap mt-8" role="alert">{note}</p>}
    <div className="btn-row mt-12">
      {active && state === "speaking" && <button type="button" className="btn sec sm" onClick={() => engine.current?.interrupt()}>말 끊기</button>}
      {active ? <button type="button" className="btn pri sm" onClick={() => end("대화를 끝냈어요. 마이크를 껐어요.")}>끝내기</button>
        : <><button type="button" className="btn sec sm" onClick={() => { end(); onClose(); }}>닫기</button>
          <button type="button" className="btn pri sm" onClick={start}>대화 시작</button></>}
    </div>
  </div>;
}
