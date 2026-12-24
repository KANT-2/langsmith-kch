"use client";
// 첫 만남. 양식 대신 대화로 이름과 요즘 신경 쓰이는 일을 물어요.
// - 이름은 한 번 되물어 "맞아요"를 받은 뒤에만 저장해요 (PATCH /api/profile, 버전 확인).
// - 신경 쓰이는 일은 기억으로 저장하지 않고 등록 화면이나 대화로 이어요. 권한(마이크·알림)은 여기서 묻지 않아요.
// - 말로 답하기: 마이크를 누른 동안만 듣고, 들은 말은 입력칸에 넣어 직접 고친 뒤 보내요.
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { MicInput } from "@/components/mic-input";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { FillButton, useFill } from "@/components/td/fill-button";
import { Face, SCENE } from "@/components/td/ui";
import { ApiError, errorMessage, v15 } from "@/lib/api";
import { finishFirstMeet, firstIntent, pickName, urgentIntent } from "@/lib/first-meet";

const HINT = "필라테스가 문 닫는대";
type Line = { by: "bot" | "me"; text: string };
type Step = "name" | "confirm" | "goal";
const HELLO: Line[] = [
  { by: "bot", text: "안녕하세요! 미리 낸 돈도, 깜빡한 약속도 대신 챙겨 드리는 떼돈이에요." },
  { by: "bot", text: "앞으로 뭐라고 불러 드릴까요? 급한 일이 있으면 그것부터 말해 주세요." },
];
const GOALS: [string, string][] = [["이용권이 있어요", "/register"], ["빌려준 돈이 있어요", "/loans/new"], ["센터에서 소식을 받았어요", "/notices/new"]];

export function OnboardingChat({ onDone }: { onDone: (name: string | null, ask?: string) => void }) {
  const router = useRouter();
  const [lines, setLines] = useState<Line[]>(HELLO);
  const [step, setStep] = useState<Step>("name");
  const [name, setName] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null), end = useRef<HTMLDivElement>(null);
  useEffect(() => { if (lines.length > HELLO.length) end.current?.scrollIntoView({ block: "end" }); }, [lines, step]);
  const { fill, justFilled } = useFill(setText, () => input.current?.focus());
  const say = (...more: Line[]) => setLines((old) => [...old, ...more]);
  const me = (t: string): Line => ({ by: "me", text: t }), bot = (t: string): Line => ({ by: "bot", text: t });

  async function saveName() {
    setBusy(true);
    try {
      const cur = await v15.profile();
      const r = await v15.saveProfile(name, cur.profile_version);
      setSaved(r.display_name ?? name);
      say(me("네, 맞아요"), bot(`${r.display_name ?? name}님, 반가워요! 요즘 신경 쓰이는 돈이나 약속이 있나요?`));
      setStep("goal");
    } catch (e) {
      const why = e instanceof ApiError && e.status === 422 && typeof e.data.detail === "string" ? e.data.detail : errorMessage(e);
      say(bot(`이름을 저장하지 못했어요. ${why}`)); setStep("name");
    } finally { setBusy(false); }
  }
  function leave(to: string | null, ask?: string) {
    finishFirstMeet();
    if (to) router.push(to); else onDone(saved, ask);
  }
  function submit() {
    const t = text.trim();
    if (!t || busy || justFilled()) return;
    setText("");
    const urgent = urgentIntent(t); // 이름 대신 급한 일을 말하면 이름 묻기를 건너뛰고 바로 이어요
    if (step === "name" && !urgent) {
      const n = pickName(t);
      if (!n) { say(me(t), bot("이름이 조금 길어요. 20자 안으로 다시 알려 주세요.")); return; }
      setName(n); say(me(t), bot(`‘${n}님’이라고 부르면 될까요?`)); setStep("confirm"); return;
    }
    if (step === "confirm" && !urgent) { const n = pickName(t); if (n) { setName(n); say(me(t), bot(`‘${n}님’이라고 부르면 될까요?`)); } return; }
    const go = urgent ?? firstIntent(t);
    if (go === "ask") return leave(null, t);
    leave({ pass: "/register", loan: "/loans/new", notice: "/notices/new", look: null }[go]);
  }

  return <ProductShell current="/">
    <div className="meet"><Face k={step === "goal" ? SCENE.listen : SCENE.hello} /></div>
    <div className="chat first" role="log" aria-label="떼돈과 첫 대화" aria-live="polite">
      {lines.map((l, i) => l.by === "me" ? <div className="msg me" key={i}>{l.text}</div>
        : <div className="botrow solo" key={i}><div className="msg bot">{l.text}</div></div>)}
      {step === "name" && <div className="picks"><button type="button" onClick={() => { say(me("나중에 알려 줄게"), bot("좋아요. 이름은 언제든 ‘나의 떼돈’에서 알려 주세요. 요즘 신경 쓰이는 돈이나 약속이 있나요?")); setStep("goal"); }}>나중에 알려 줄게요</button></div>}
      {step === "confirm" && <div className="picks">
        <button type="button" className="on" disabled={busy} onClick={saveName}>{busy ? "저장하고 있어요…" : "네, 맞아요"}</button>
        <button type="button" disabled={busy} onClick={() => { say(me("다시 알려 줄게"), bot("네, 다시 알려 주세요.")); setStep("name"); input.current?.focus(); }}>다시 알려 줄게요</button></div>}
      {step === "goal" && <div className="picks">{GOALS.map(([l, href]) => <button type="button" key={href} onClick={() => leave(href)}>{l}</button>)}
        <button type="button" onClick={() => leave(null)}>먼저 둘러볼게요</button></div>}
      <div ref={end} style={{ scrollMarginBottom: 200 }} />
    </div>
    <div className="composer">
      <form className="box say" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <span className="pal" aria-hidden="true"><Face k={SCENE.speak} /></span>
        <input ref={input} aria-label="떼돈에게 답하기" maxLength={500} value={text} disabled={busy} onChange={(e) => setText(e.target.value)}
          placeholder={HINT} />
        <MicInput disabled={busy} onText={(t) => { setText(t); input.current?.focus(); }} />
        {text ? <button type="submit" className="send" aria-label="보내기" disabled={busy || !text.trim()}><TdIcon name="send" /></button>
          : <FillButton text={HINT} disabled={busy} onFill={fill} />}
      </form>
    </div>
  </ProductShell>;
}
