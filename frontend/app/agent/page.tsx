"use client";
// V3 에이전트 대화 (v1.5). POST /api/agent/chat — 서버는 읽기 도구만 쓰고, 바꾸는 요청은 확인 카드(pending_confirmation)로만 돌려줘요.
// 확인 카드를 실행하는 API는 없어서 이 화면은 절대 대신 실행하지 않고, 직접 할 수 있는 화면으로만 안내해요.
// 외부 발송·결제는 서버가 막아요(blocked). 오늘 브리핑 듣기: POST /api/voice/briefing (키가 없으면 대본 + 짧은 무음).
// 음성으로 말하기: 마이크 녹음 → POST /api/voice/transcribe → 들은 말을 입력칸에서 확인·수정 → 직접 보내기(channel voice) → 답변 읽어 주기.
// 키가 없을 때(stub) 서버가 주는 "안녕하세요"·무음은 인식·재생 성공으로 쓰지 않아요(lib/voice.ts).
// 대화 내용은 서버에 남지 않아 새로고침하면 처음부터 시작해요.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Chip, Face, Guard } from "@/components/td/ui";
import { errorMessage, wave, type AgentReply, type VoiceBriefing } from "@/lib/api";
import { MAX_RECORD_S, SPEECH_NOTE, TRANSCRIPT_NOTE, clock, formatFromMime, micErrorMessage, pickRecordingFormat, recordingBlocker,
  speechOutcome, sttErrorMessage, transcriptOutcome, type RecordingFormat } from "@/lib/voice";
import { BLOCK_LABEL, audioSrc, confirmationScreen } from "@/lib/agent";
import { BRAND_TO } from "@/lib/brand";
import { VoiceConversation } from "@/components/voice-conversation";

type Turn = { id: number; me: string; voice?: boolean; reply?: AgentReply; error?: string; dismissed?: boolean;
  speech?: "loading" | "playing"; speechNote?: string };
type Rec = "idle" | "asking" | "recording" | "transcribing";
const SUGGEST = ["내 이용권 보여 줘", "확인할 알림 있어?", "빌려준 돈 언제 받기로 했지?", "이번 주 브리핑 해 줘"];

export default function Agent() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const seq = useRef(0);
  const end = useRef<HTMLDivElement>(null);
  // 브리핑 듣기
  const [brief, setBrief] = useState<VoiceBriefing | null>(null);
  const [voice, setVoice] = useState<"idle" | "loading" | "playing" | "error">("idle");
  const [voiceErr, setVoiceErr] = useState("");
  const audio = useRef<HTMLAudioElement | null>(null);
  // 음성으로 말하기
  const [rec, setRec] = useState<Rec>("idle");
  const [recNote, setRecNote] = useState<{ text: string; tone: "info" | "warn" | "error" } | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [fromVoice, setFromVoice] = useState(false);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);
  const cancelled = useRef(false);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [talk, setTalk] = useState(false); // 음성 5단계 연속 대화 패널
  function release() {
    if (timer.current) { clearInterval(timer.current); timer.current = null; }
    stream.current?.getTracks().forEach((t) => t.stop()); stream.current = null;
  }
  useEffect(() => () => { audio.current?.pause(); audio.current = null; cancelled.current = true; if (recorder.current?.state === "recording") recorder.current.stop(); release(); }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns]);

  async function ask(raw: string, viaVoice = false) {
    const message = raw.trim();
    if (!message || lock.current) return;
    lock.current = true; setBusy(true); setText(""); setFromVoice(false); setRecNote(null);
    const id = ++seq.current;
    setTurns((t) => [...t, { id, me: message, voice: viaVoice }]);
    try {
      const reply = await wave.chat(message.slice(0, 2000), viaVoice ? "voice" : "text");
      setTurns((t) => t.map((x) => x.id === id ? { ...x, reply } : x));
      if (viaVoice && reply.reply) void speakReply(id, reply.reply);
    } catch (e) {
      setTurns((t) => t.map((x) => x.id === id ? { ...x, error: errorMessage(e) } : x));
    } finally { lock.current = false; setBusy(false); }
  }
  const patchTurn = (id: number, p: Partial<Turn>) => setTurns((all) => all.map((x) => x.id === id ? { ...x, ...p } : x));
  // 재생 중인 소리는 하나만: 브리핑이든 답변이든 새로 틀기 전에 앞의 것을 멈춰요.
  function stopAll() {
    audio.current?.pause(); audio.current = null;
    setVoice((v) => v === "playing" ? "idle" : v);
    setTurns((all) => all.some((x) => x.speech === "playing") ? all.map((x) => x.speech === "playing" ? { ...x, speech: undefined } : x) : all);
  }
  function stop() { stopAll(); setVoice("idle"); }
  async function speakReply(id: number, script: string) {
    stopAll();
    patchTurn(id, { speech: "loading", speechNote: undefined });
    try {
      const b = await wave.speak(script);
      const out = speechOutcome(b);
      const src = out.kind === "real" ? audioSrc(b.audio_content_type, b.audio_base64) : null;
      if (!src) { patchTurn(id, { speech: undefined, speechNote: out.kind === "no_key" ? SPEECH_NOTE.no_key : SPEECH_NOTE.fallback }); return; }
      const a = new Audio(src);
      audio.current = a;
      const done = (note?: string) => { if (audio.current === a) { audio.current = null; patchTurn(id, { speech: undefined, speechNote: note }); } };
      a.onended = () => done();
      a.onerror = () => done("음성을 재생하지 못했어요. 글로 읽어 주세요.");
      await a.play();
      patchTurn(id, { speech: "playing" });
    } catch (e) {
      audio.current = null;
      patchTurn(id, { speech: undefined, speechNote: e instanceof DOMException ? "브라우저가 자동 재생을 막았어요. 듣기를 다시 눌러 주세요." : errorMessage(e) });
    }
  }
  async function listen() {
    if (voice === "loading") return;
    if (voice === "playing") return stop();
    stopAll();
    setVoice("loading"); setVoiceErr("");
    try {
      const b = await wave.voiceBriefing();
      setBrief(b);
      // 키가 없을 때의 짧은 무음은 "읽는 중"으로 보이지 않게 틀지 않아요.
      const src = speechOutcome(b).kind === "real" ? audioSrc(b.audio_content_type, b.audio_base64) : null;
      if (!src) { setVoice("idle"); return; }
      const a = new Audio(src);
      audio.current = a;
      a.onended = () => { if (audio.current === a) { audio.current = null; setVoice("idle"); } };
      a.onerror = () => { if (audio.current === a) { audio.current = null; setVoice("error"); setVoiceErr("음성을 재생하지 못했어요. 아래 글로 읽어 주세요."); } };
      await a.play();
      setVoice("playing");
    } catch (e) {
      audio.current = null;
      setVoice("error"); setVoiceErr(e instanceof DOMException ? "브라우저가 재생을 막았어요. 다시 눌러 주세요." : errorMessage(e));
    }
  }

  async function startRec() {
    if (rec !== "idle" || busy) return;
    setRecNote(null);
    const blocker = recordingBlocker({ secure: window.isSecureContext, hasMedia: !!navigator.mediaDevices?.getUserMedia,
      hasRecorder: typeof MediaRecorder !== "undefined" });
    const fmt: RecordingFormat | null = blocker ? null : pickRecordingFormat((m) => MediaRecorder.isTypeSupported(m));
    if (blocker || !fmt) { setRecNote({ text: blocker ?? "이 브라우저의 녹음 형식은 아직 못 읽어요. 글로 입력해 주세요.", tone: "warn" }); return; }
    stopAll();
    setRec("asking");
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.current = s;
      const r = new MediaRecorder(s, { mimeType: fmt.mime });
      recorder.current = r; chunks.current = []; cancelled.current = false;
      r.ondataavailable = (ev) => { if (ev.data.size) chunks.current.push(ev.data); };
      r.onstop = () => { release(); void upload(formatFromMime(r.mimeType, fmt)); };
      r.start();
      setElapsed(0); setRec("recording");
      const started = Date.now();
      timer.current = setInterval(() => {
        const sec = (Date.now() - started) / 1000;
        setElapsed(sec);
        if (sec >= MAX_RECORD_S && r.state === "recording") r.stop();
      }, 250);
    } catch (e) {
      release(); setRec("idle");
      setRecNote({ text: micErrorMessage(e), tone: "error" });
    }
  }
  function stopRec(cancel = false) {
    cancelled.current = cancel;
    if (recorder.current?.state === "recording") recorder.current.stop(); else { release(); setRec("idle"); }
  }
  async function upload(fmt: RecordingFormat) {
    recorder.current = null;
    if (cancelled.current) { setRec("idle"); setRecNote({ text: "녹음을 취소했어요.", tone: "info" }); return; }
    const blob = new Blob(chunks.current, { type: fmt.type }); chunks.current = [];
    if (!blob.size) { setRec("idle"); setRecNote({ text: TRANSCRIPT_NOTE.empty, tone: "warn" }); return; }
    setRec("transcribing");
    try {
      const out = transcriptOutcome(await wave.transcribe(blob, `voice.${fmt.ext}`));
      if (out.kind === "real") {
        setText(out.text); setFromVoice(true);
        setRecNote({ text: "들은 말이에요. 틀린 곳은 고친 뒤 보내기를 눌러 주세요.", tone: "info" });
        setTimeout(() => inputRef.current?.focus(), 0);
      } else setRecNote({ text: TRANSCRIPT_NOTE[out.kind], tone: "warn" });
    } catch (e) {
      setRecNote({ text: sttErrorMessage(e), tone: "error" });
    } finally { setRec("idle"); }
  }

  const listenBtn = <button type="button" className="ib" aria-label={voice === "playing" ? "브리핑 멈추기" : "오늘 브리핑 듣기"} disabled={voice === "loading"} onClick={listen}>
    <TdIcon name={voice === "playing" ? "pause" : "volume"} /></button>;
  return <ProductShell current="/agent" title={BRAND_TO} action={listenBtn}>
    <div className="chat" style={{ paddingBottom: 150 }}>
      <span className="day">오늘</span>
      {(brief || voice !== "idle") && <div className="botrow"><span className="av"><Face k="E15" /></span><div className="msg bot">
        <b style={{ display: "block", marginBottom: 4 }}>오늘 브리핑{voice === "playing" ? " · 읽는 중" : voice === "loading" ? " · 준비 중" : ""}</b>
        {voice === "loading" && !brief ? "브리핑을 만들고 있어요." : brief?.script}
        {brief && voice !== "loading" && (() => { const k = speechOutcome(brief).kind;
          return k === "real" ? null : <span className="cap" role="status" style={{ display: "block", marginTop: 6 }}>{SPEECH_NOTE[k]}</span>; })()}
        {voiceErr && <span className="cap" role="alert" style={{ display: "block", marginTop: 6, color: "var(--red)" }}>{voiceErr}</span>}
        {voice === "playing" && <button type="button" className="btn xs sec mt-8" onClick={stop}>멈추기</button>}
      </div></div>}
      <div className="botrow"><span className="av"><Face k="E04" /></span><div className="msg bot">무엇이 궁금해요?<br />약속을 읽고 알려 드려요. 바꾸거나 보내는 건 항상 직접 정하세요.</div></div>
      {turns.map((t) => <div key={t.id} style={{ display: "contents" }}>
        <div className="msg me">{t.voice && <span style={{ display: "flex", alignItems: "center", gap: 4, fontSize: 12, fontWeight: 700, opacity: .85, marginBottom: 2 }}>
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" /></svg>음성으로 말함</span>}{t.me}</div>
        <div className="botrow"><span className="av"><Face k={t.error ? "E14" : t.reply?.pending_confirmation ? "E09" : "E07"} /></span><div className="msg bot">
          {!t.reply && !t.error && <span role="status">살펴보고 있어요…</span>}
          {t.error && <span role="alert">{t.error}</span>}
          {t.reply && <>{t.reply.reply}
            {t.reply.reply && <span style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 8 }}>
              {t.speech === "playing"
                ? <button type="button" className="btn xs sec" onClick={stop} aria-label="답변 읽기 멈추기"><TdIcon name="pause" /> 멈추기</button>
                : <button type="button" className="btn xs sec" disabled={t.speech === "loading"} aria-label="답변 듣기" onClick={() => speakReply(t.id, t.reply!.reply)}>
                  <TdIcon name="volume" /> {t.speech === "loading" ? "소리 만드는 중…" : "듣기"}</button>}
              {t.speech === "playing" && <span className="cap" role="status">읽는 중</span>}
            </span>}
            {t.speechNote && <span className="cap" role="status" style={{ display: "block", marginTop: 6 }}>{t.speechNote}</span>}
            {t.reply.blocked && <Guard tone="amber" icon="lock">{BLOCK_LABEL[t.reply.blocked.reason] ?? "이 요청은 실행하지 않아요"}. {t.reply.blocked.detail}</Guard>}
            {t.reply.pending_confirmation && !t.dismissed && (() => {
              const c = t.reply.pending_confirmation, go = confirmationScreen(c.action);
              return <div className="rcard mt-12" role="group" aria-label="확인 카드">
                <div className="row" style={{ gap: 6 }}><Chip tone="amber" sm>확인 필요 · 실행 안 함</Chip></div>
                <p className="sub mt-8">{c.summary}</p>
                <p className="cap mt-8">제가 대신 바꾸지 않아요. 직접 화면에서 확인하고 정해 주세요. 이 카드는 {new Date(c.expires_at).toLocaleTimeString("ko-KR", { timeZone: "Asia/Seoul", hour: "numeric", minute: "2-digit" })}까지 유효해요.</p>
                <div className="ra mt-12" style={{ display: "flex", gap: 8 }}>
                  {go && <Link className="btn sm pri" href={go.href}>{go.label}</Link>}
                  <button type="button" className="btn sm sec" onClick={() => setTurns((all) => all.map((x) => x.id === t.id ? { ...x, dismissed: true } : x))}>그만두기</button>
                </div></div>;
            })()}
            {t.reply.pending_confirmation && t.dismissed && <span className="cap" style={{ display: "block", marginTop: 6 }}>그만뒀어요. 아무것도 바꾸지 않았어요.</span>}
          </>}
        </div></div>
      </div>)}
      <div ref={end} />
    </div>
    <div className="composer">
      {talk && <VoiceConversation onClose={() => setTalk(false)} onTurn={(me, reply) => { stopAll(); const id = ++seq.current; setTurns((t) => [...t, { id, me, voice: true, reply }]); }} />}
      {!talk && <button type="button" className="btn xs sec" style={{ margin: "0 4px 8px" }} disabled={busy || rec !== "idle"} onClick={() => { stopAll(); setTalk(true); }}>
        <TdIcon name="mic" /> 말로 이어서 대화하기</button>}
      <div className="sugg">{SUGGEST.map((q) => <button key={q} type="button" disabled={busy} onClick={() => ask(q)}>{q}</button>)}</div>
      {(rec !== "idle" || recNote || busy) && <p className="cap" role={recNote?.tone === "error" ? "alert" : "status"} aria-live="polite"
        style={{ margin: "0 4px 8px", color: recNote?.tone === "error" && rec === "idle" ? "var(--red)" : undefined }}>
        {rec === "asking" ? "마이크 권한을 묻고 있어요. 브라우저 창에서 허용을 눌러 주세요."
          : rec === "recording" ? `녹음 중 ${clock(elapsed)} / ${clock(MAX_RECORD_S)} · 다 말했으면 '다 말했어요'를 눌러 주세요.`
          : rec === "transcribing" ? "들은 말을 글자로 바꾸고 있어요…"
          : busy ? "답변을 만들고 있어요…" : recNote?.text}</p>}
      {rec === "recording" ? <div className="box" role="group" aria-label="녹음 중">
        <span style={{ flex: 1, fontSize: 15.5, fontWeight: 700, color: "var(--red)" }}>● 녹음 중 {clock(elapsed)}</span>
        <button type="button" className="ib" aria-label="녹음 취소" onClick={() => stopRec(true)}><TdIcon name="x" /></button>
        <button type="button" className="send" aria-label="다 말했어요" onClick={() => stopRec()}><TdIcon name="check" /></button>
      </div> : <form className="box" onSubmit={(e) => { e.preventDefault(); ask(text, fromVoice); }}>
        <input ref={inputRef} placeholder="예: 친구 B 언제 갚기로 했지?" maxLength={2000} value={text} disabled={busy || rec !== "idle"} aria-label="메시지"
          onChange={(e) => { setText(e.target.value); if (!e.target.value) setFromVoice(false); }} />
        <button type="button" className="ib" aria-label="음성으로 말하기" disabled={busy || rec !== "idle" || talk} onClick={startRec}
          style={{ width: 40, height: 40 }}><TdIcon name="mic" /></button>
        <button type="submit" className="send" aria-label="보내기" disabled={busy || rec !== "idle" || !text.trim()}><TdIcon name="send" /></button>
      </form>}
    </div>
  </ProductShell>;
}
