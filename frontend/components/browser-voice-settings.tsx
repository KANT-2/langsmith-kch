"use client";
// 무료 브라우저 음성 설정 (기기마다 저장). 서버 음성 모델이 없을 때 쓰는 목소리와 엔진을 골라요.
// 목록은 이 기기·브라우저에 설치된 한국어 목소리뿐이에요. 음성 인식은 브라우저 제조사 서버를 거칠 수 있어요.
import { useEffect, useState } from "react";
import { browserEnv, koreanVoices, saveBrowserVoice, savedBrowserVoice, speakBrowser, stopBrowserSpeech, type EnginePref, type VoiceLike } from "@/lib/browser-voice";

const PREF_LABEL: Record<EnginePref, string> = { auto: "자동(서버 음성이 없으면 브라우저)", browser: "항상 브라우저 음성", server: "서버 음성만" };

export function BrowserVoiceSettings() {
  const [voices, setVoices] = useState<VoiceLike[]>([]);
  const [saved, setSaved] = useState<{ name: string | null; pref: EnginePref }>(() => (typeof window === "undefined" ? { name: null, pref: "auto" } : savedBrowserVoice()));
  const [env] = useState(() => { const e = typeof window === "undefined" ? null : browserEnv(); return { hasSynthesis: !!e?.hasSynthesis, hasRecognition: !!e?.hasRecognition }; });
  const [playing, setPlaying] = useState<string | null>(null);
  useEffect(() => {
    if (!("speechSynthesis" in window)) return;
    const load = () => setVoices(koreanVoices(window.speechSynthesis.getVoices()));
    const first = setTimeout(load, 0); window.speechSynthesis.addEventListener("voiceschanged", load);
    return () => { clearTimeout(first); window.speechSynthesis.removeEventListener("voiceschanged", load); stopBrowserSpeech(); };
  }, []);
  const update = (v: Partial<typeof saved>) => { const next = { ...saved, ...v }; setSaved(next); saveBrowserVoice(next); };
  async function preview(name: string) {
    if (playing === name) { stopBrowserSpeech(); setPlaying(null); return; }
    setPlaying(name);
    try { await speakBrowser("안녕하세요, 떼돈이에요. 남은 금액 1,620,000원도 끝까지 챙길게요.", { voiceName: name, style: "bright" }); } finally { setPlaying(null); }
  }
  return <div className="card tight mt-12" aria-label="이 기기 목소리">
    <b style={{ fontSize: 15 }}>이 기기 목소리 · 무료 브라우저 음성</b>
    <p className="cap mt-4">말하기 {env.hasSynthesis ? "가능" : "불가"} · 듣기 {env.hasRecognition ? "가능(브라우저 서버를 거칠 수 있어요)" : "불가 — 글로 입력해 주세요"}</p>
    <div role="radiogroup" aria-label="음성 엔진" className="stack mt-12" style={{ gap: 6 }}>
      {(Object.keys(PREF_LABEL) as EnginePref[]).map((p) => <label key={p} className="row" style={{ gap: 8, alignItems: "center", fontSize: 14 }}>
        <input type="radio" name="engine" checked={saved.pref === p} onChange={() => update({ pref: p })} />{PREF_LABEL[p]}</label>)}
    </div>
    {env.hasSynthesis && (voices.length ? <div role="radiogroup" aria-label="한국어 목소리" className="stack mt-12" style={{ gap: 6 }}>
      {voices.map((v) => <div key={v.name} className="row" style={{ gap: 8, alignItems: "center", justifyContent: "space-between" }}>
        <label className="row" style={{ gap: 8, alignItems: "center", fontSize: 14, minWidth: 0 }}>
          <input type="radio" name="bvoice" checked={(saved.name ?? voices[0]?.name) === v.name} onChange={() => update({ name: v.name })} />
          <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{v.name}{v.localService ? " · 기기 안" : " · 온라인"}</span></label>
        <button type="button" className="btn xs sec" style={{ flex: "none" }} onClick={() => preview(v.name)} aria-label={`${v.name} 미리 듣기`}>{playing === v.name ? "멈추기" : "미리 듣기"}</button>
      </div>)}
    </div> : <p className="cap mt-8">이 기기에 한국어 목소리가 없어요. 운영체제 설정에서 한국어 음성을 추가하면 보여요.</p>)}
  </div>;
}
