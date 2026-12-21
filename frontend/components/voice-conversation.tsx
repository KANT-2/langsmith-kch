"use client";
// 음성 5단계 연속 대화 (V5-01~06·08~14). 기술 선정(V5-07): 턴 기반 STT→Agent→TTS 자동 루프.
// Realtime은 키·비용 승인 후 후보로 남기고(docs/voice/VOICE_COMPARISON.md), 이 루프가 실패 시 복구 경로이기도 해요.
// - 마이크는 '대화 시작'을 누른 동안만. 녹음 중 표시, 언제든 '끝내기'로 마이크·재생·분석기를 모두 정리
// - 발화 감지(VAD)로 말 시작·끝을 잡고, 답을 읽는 중에 말을 시작하면 재생을 멈춰요(끼어들기)
// - 에코: 브라우저 echoCancellation + 재생 중에는 감지 문턱을 높여요
// - 승인·발송은 음성으로 하지 않아요. 바꾸는 요청은 서버가 확인 카드만 돌려주고 실행 API가 없어요
// - 화면 한도 5분·20턴·1분 무응답, 서버 한도(세션·서비스 전체)는 따로 강제 → 429면 끝내요
import { useEffect, useRef, useState } from "react";
import { Face } from "@/components/td/ui";
import { ApiError, errorMessage, wave, type AgentReply } from "@/lib/api";
import { audioSrc } from "@/lib/agent";
import { formatFromMime, micErrorMessage, pickRecordingFormat, recordingBlocker, speechOutcome, transcriptOutcome, TRANSCRIPT_NOTE, type RecordingFormat } from "@/lib/voice";
import { DEFAULT_VAD, LIMIT_NOTE, MAX_CONSECUTIVE_ERRORS, VOICE_FACE, VOICE_STATE_LABEL, conversationError, conversationLimit, rmsOf, vadInit, vadStep,
  type AgentVoiceState, type VadState } from "@/lib/voice-agent";

type Props = { onTurn: (me: string, reply: AgentReply) => void; onClose: () => void };
type Ui = { state: (s: AgentVoiceState) => void; note: (n: string) => void; heard: (t: string) => void; ended: () => void; turn: (me: string, reply: AgentReply) => void };

// 마이크·분석기·녹음기·재생을 한곳에서 관리하는 엔진 (화면 렌더와 분리)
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
  private busy = false;
  private startedAt = 0;
  private lastActivity = 0;
  private turns = 0;
  private errors = 0;
  private discard = false;
  private phase: AgentVoiceState = "idle";
  constructor(private ui: Ui) {}

  private set(s: AgentVoiceState) { this.phase = s; this.ui.state(s); }
  private stopPlayback() { this.audio?.pause(); this.audio = null; }

  cleanup() {
    if (this.tick) clearInterval(this.tick);
    this.tick = null;
    if (this.recorder?.state === "recording") { this.discard = true; this.recorder.stop(); }
    this.recorder = null;
    this.stream?.getTracks().forEach((t) => t.stop()); this.stream = null;
    void this.ctx?.close().catch(() => {}); this.ctx = null; this.analyser = null;
    this.stopPlayback();
  }

  end(message?: string) { this.cleanup(); this.set("idle"); this.ui.ended(); if (message) this.ui.note(message); }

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
    const playing = this.phase === "speaking";
    const [next, ev] = vadStep(this.vad, rmsOf(buf), performance.now(), DEFAULT_VAD, playing);
    this.vad = next;
    if (!ev) return;
    if (ev === "speech_start") {
      if (this.phase === "thinking") return; // 답을 만드는 중에는 새 발화를 받지 않아요
      if (playing) this.stopPlayback(); // 끼어들기: 말을 시작하면 읽기를 멈춰요
      this.lastActivity = Date.now();
      this.beginRecording(); this.set("hearing");
    } else if (ev === "speech_too_short") {
      if (this.recorder?.state === "recording") { this.discard = true; this.recorder.stop(); }
      if (this.phase === "hearing") this.set("listening");
    } else if (this.recorder?.state === "recording") {
      this.discard = false; this.recorder.stop(); // speech_end · speech_max → 보내기
    }
  }

  private beginRecording() {
    if (!this.stream || !this.fmt || this.recorder?.state === "recording") return;
    const base = this.fmt;
    const rec = new MediaRecorder(this.stream, { mimeType: base.mime });
    this.recorder = rec; this.chunks = []; this.discard = false;
    rec.ondataavailable = (e) => { if (e.data.size) this.chunks.push(e.data); };
    rec.onstop = () => {
      const fmt = formatFromMime(rec.mimeType, base); const blob = new Blob(this.chunks, { type: fmt.type }); this.chunks = [];
      if (!this.discard && blob.size && this.stream) void this.turn(blob, fmt);
    };
    rec.start();
  }

  private async turn(blob: Blob, fmt: RecordingFormat) {
    if (this.busy) return;
    this.busy = true; this.set("thinking");
    try {
      const out = transcriptOutcome(await wave.transcribe(blob, `voice.${fmt.ext}`));
      if (out.kind !== "real") { // 키 없는 시험 모드의 가짜 전사는 대화로 쓰지 않아요
        if (out.kind === "no_key") return this.end(TRANSCRIPT_NOTE.no_key);
        this.set("listening"); this.ui.note(TRANSCRIPT_NOTE[out.kind]); return;
      }
      this.ui.heard(out.text);
      const reply = await wave.chat(out.text.slice(0, 2000), "voice");
      this.ui.turn(out.text, reply); this.turns += 1; this.errors = 0; this.lastActivity = Date.now();
      if (!this.stream) return;
      if (!reply.reply) { this.set("listening"); return; }
      const speech = await wave.speakAs(reply.reply, reply.pending_confirmation || reply.blocked ? "careful" : "calm");
      const src = speechOutcome(speech).kind === "real" ? audioSrc(speech.audio_content_type, speech.audio_base64) : null;
      if (!src || !this.stream) { this.set(reply.pending_confirmation ? "check" : "listening"); return; }
      const a = new Audio(src); this.audio = a;
      a.onended = () => { if (this.audio === a) { this.audio = null; this.lastActivity = Date.now(); if (this.stream) this.set("listening"); } };
      a.onerror = () => { if (this.audio === a) { this.audio = null; if (this.stream) this.set("listening"); } };
      this.set("speaking"); await a.play();
    } catch (e) {
      const status = e instanceof ApiError ? e.status : null;
      const { note, retry } = conversationError(e instanceof DOMException ? null : status);
      this.errors += 1;
      if (!retry || this.errors > MAX_CONSECUTIVE_ERRORS) return this.end(e instanceof ApiError || e instanceof DOMException ? note : errorMessage(e));
      this.ui.note(note); this.set("relief");
      setTimeout(() => { if (this.stream && this.phase === "relief") this.set("listening"); }, 900);
    } finally { this.busy = false; }
  }
}

export function VoiceConversation({ onTurn, onClose }: Props) {
  const [state, setState] = useState<AgentVoiceState>("idle");
  const [active, setActive] = useState(false);
  const [note, setNote] = useState("");
  const [heard, setHeard] = useState("");
  const engine = useRef<ConversationEngine | null>(null);
  const turnRef = useRef(onTurn);
  useEffect(() => { turnRef.current = onTurn; }, [onTurn]);
  useEffect(() => () => engine.current?.cleanup(), []);

  async function start() {
    setNote(""); setHeard("");
    engine.current?.cleanup();
    const e = new ConversationEngine({ state: setState, note: setNote, heard: setHeard, ended: () => setActive(false), turn: (me, reply) => turnRef.current(me, reply) });
    engine.current = e;
    if (await e.start()) setActive(true);
  }
  const end = (message?: string) => { engine.current?.end(message); engine.current = null; };

  return <div className="card tight" role="region" aria-label="떼돈과 연속 대화" style={{ marginBottom: 8 }}>
    <div className="row" style={{ gap: 12, alignItems: "center" }}>
      <span style={{ width: 56, height: 56, flex: "none" }} className={state === "speaking" ? "bob" : ""}><Face k={VOICE_FACE[state]} /></span>
      <div style={{ flex: 1 }} aria-live="polite">
        <b style={{ fontSize: 15 }}>{active ? <><span style={{ color: "var(--red)" }} aria-hidden="true">● </span>대화 중 · 마이크 켜짐</> : "말로 이어서 대화하기"}</b>
        <p className="cap" role="status">{active ? VOICE_STATE_LABEL[state] : "시작을 누르면 말이 끝날 때마다 알아서 답해요. 승인·발송은 음성으로 하지 않아요."}</p>
        {heard && active && <p className="cap" style={{ marginTop: 2 }}>들은 말: {heard}</p>}
      </div>
    </div>
    {note && <p className="cap mt-8" role="alert">{note}</p>}
    <div className="btn-row mt-12">
      {active ? <button type="button" className="btn pri sm" onClick={() => end("대화를 끝냈어요. 마이크를 껐어요.")}>끝내기</button>
        : <><button type="button" className="btn sec sm" onClick={() => { end(); onClose(); }}>닫기</button>
          <button type="button" className="btn pri sm" onClick={start}>대화 시작</button></>}
    </div>
  </div>;
}
