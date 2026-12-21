"use client";
// V3 에이전트 대화 (v1.5). POST /api/agent/chat — 서버는 읽기 도구만 쓰고, 바꾸는 요청은 확인 카드(pending_confirmation)로만 돌려줘요.
// 확인 카드를 실행하는 API는 없어서 이 화면은 절대 대신 실행하지 않고, 직접 할 수 있는 화면으로만 안내해요.
// 외부 발송·결제는 서버가 막아요(blocked). 오늘 브리핑 듣기: POST /api/voice/briefing (키가 없으면 대본 + 짧은 무음).
// 대화 내용은 서버에 남지 않아 새로고침하면 처음부터 시작해요.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Chip, Face, Guard } from "@/components/td/ui";
import { errorMessage, wave, type AgentReply, type VoiceBriefing } from "@/lib/api";
import { BLOCK_LABEL, audioSrc, confirmationScreen } from "@/lib/agent";
import { BRAND_TO } from "@/lib/brand";

type Turn = { id: number; me: string; reply?: AgentReply; error?: string; dismissed?: boolean };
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
  useEffect(() => () => { audio.current?.pause(); audio.current = null; }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns]);

  async function ask(raw: string) {
    const message = raw.trim();
    if (!message || lock.current) return;
    lock.current = true; setBusy(true); setText("");
    const id = ++seq.current;
    setTurns((t) => [...t, { id, me: message }]);
    try {
      const reply = await wave.chat(message.slice(0, 2000));
      setTurns((t) => t.map((x) => x.id === id ? { ...x, reply } : x));
    } catch (e) {
      setTurns((t) => t.map((x) => x.id === id ? { ...x, error: errorMessage(e) } : x));
    } finally { lock.current = false; setBusy(false); }
  }
  function stop() { audio.current?.pause(); audio.current = null; setVoice("idle"); }
  async function listen() {
    if (voice === "loading") return;
    if (voice === "playing") return stop();
    setVoice("loading"); setVoiceErr("");
    try {
      const b = await wave.voiceBriefing();
      setBrief(b);
      const src = audioSrc(b.audio_content_type, b.audio_base64);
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

  const listenBtn = <button type="button" className="ib" aria-label={voice === "playing" ? "브리핑 멈추기" : "오늘 브리핑 듣기"} disabled={voice === "loading"} onClick={listen}>
    <TdIcon name={voice === "playing" ? "pause" : "volume"} /></button>;
  return <ProductShell current="/agent" title={BRAND_TO} action={listenBtn}>
    <div className="chat" style={{ paddingBottom: 150 }}>
      <span className="day">오늘</span>
      {(brief || voice !== "idle") && <div className="botrow"><span className="av"><Face k="E15" /></span><div className="msg bot">
        <b style={{ display: "block", marginBottom: 4 }}>오늘 브리핑{voice === "playing" ? " · 읽는 중" : voice === "loading" ? " · 준비 중" : ""}</b>
        {voice === "loading" && !brief ? "브리핑을 만들고 있어요." : brief?.script}
        {brief?.provider === "stub" && <span className="cap" style={{ display: "block", marginTop: 6 }}>음성 키가 없어 소리 대신 짧은 무음을 틀어요. 글로 읽어 주세요.</span>}
        {brief?.warning && <span className="cap" style={{ display: "block", marginTop: 6 }}>{brief.warning}</span>}
        {voiceErr && <span className="cap" role="alert" style={{ display: "block", marginTop: 6, color: "var(--red)" }}>{voiceErr}</span>}
        {voice === "playing" && <button type="button" className="btn xs sec mt-8" onClick={stop}>멈추기</button>}
      </div></div>}
      <div className="botrow"><span className="av"><Face k="E04" /></span><div className="msg bot">무엇이 궁금해요?<br />약속을 읽고 알려 드려요. 바꾸거나 보내는 건 항상 직접 정하세요.</div></div>
      {turns.map((t) => <div key={t.id} style={{ display: "contents" }}>
        <div className="msg me">{t.me}</div>
        <div className="botrow"><span className="av"><Face k={t.error ? "E14" : t.reply?.pending_confirmation ? "E09" : "E07"} /></span><div className="msg bot">
          {!t.reply && !t.error && <span role="status">살펴보고 있어요…</span>}
          {t.error && <span role="alert">{t.error}</span>}
          {t.reply && <>{t.reply.reply}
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
      <div className="sugg">{SUGGEST.map((q) => <button key={q} type="button" disabled={busy} onClick={() => ask(q)}>{q}</button>)}</div>
      <form className="box" onSubmit={(e) => { e.preventDefault(); ask(text); }}>
        <input placeholder="예: 친구 B 언제 갚기로 했지?" maxLength={2000} value={text} disabled={busy} aria-label="메시지" onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="send" aria-label="보내기" disabled={busy || !text.trim()}><TdIcon name="send" /></button>
      </form>
    </div>
  </ProductShell>;
}
