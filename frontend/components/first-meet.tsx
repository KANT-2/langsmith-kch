"use client";
// 첫 만남 (O1·O2 이름 설정 + 음성 3단계 V3-03 목소리 고르기 + 4단계 V4-02 인사 듣기).
// 이름이 아직 없을 때 홈 위에 한 번 보여요. 캐릭터는 떼돈 하나, 고르는 건 목소리만. 건너뛰어도 돼요.
// 인사 소리는 사용자가 '미리 듣기'를 눌렀을 때만 나와요(자동 재생 없음).
import { useState } from "react";
import { Face } from "@/components/td/ui";
import { ApiError, errorMessage, v15 } from "@/lib/api";
import { VoiceSettings } from "@/components/voice-settings";

const KEY = "td.first-meet.skipped";
function skipped(): boolean { try { return window.localStorage.getItem(KEY) === "1"; } catch { return false; } }
function remember() { try { window.localStorage.setItem(KEY, "1"); } catch { /* 저장소가 막혀도 이번 화면에서는 닫혀요 */ } }

export function FirstMeet({ name, onNamed }: { name: string | null; onNamed: (n: string) => void }) {
  const [hidden, setHidden] = useState(() => typeof window !== "undefined" && skipped());
  const [step, setStep] = useState<"name" | "voice">("name");
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (hidden || (name && step === "name")) return null;

  async function saveName() {
    setBusy(true); setError("");
    try {
      const cur = await v15.profile();
      const saved = await v15.saveProfile(value.trim(), cur.profile_version);
      onNamed(saved.display_name ?? value.trim());
      setStep("voice");
    } catch (e) {
      setError(e instanceof ApiError && e.status === 422 && typeof e.data.detail === "string" ? e.data.detail : errorMessage(e));
    } finally { setBusy(false); }
  }
  const close = () => { remember(); setHidden(true); };

  return <div className="card mint-soft mt-12" role="region" aria-label="처음 만났어요">
    <div className="row" style={{ gap: 12, alignItems: "center" }}>
      <span style={{ width: 56, height: 56, flex: "none" }}><Face k={step === "name" ? "E15" : "E23"} /></span>
      <div><b style={{ fontSize: 16 }}>{step === "name" ? "처음 만났어요. 뭐라고 부를까요?" : "제 목소리도 골라 주세요"}</b>
        <p className="cap">{step === "name" ? "이름은 화면 인사에만 써요. 요청서·알림에는 넣지 않아요." : "답을 읽어 줄 때 이 목소리로 말해요. 나중에 설정에서 바꿀 수 있어요."}</p></div>
    </div>
    {step === "name" ? <>
      <div className="field mt-12"><label htmlFor="fm-name">부를 이름</label>
        <input id="fm-name" className="inp" maxLength={20} placeholder="예: 민지" value={value} disabled={busy} onChange={(e) => setValue(e.target.value)} /></div>
      {error && <div className="td-err mt-8" role="alert">{error}</div>}
      <div className="btn-row mt-12">
        <button type="button" className="btn sec sm" onClick={close}>건너뛰기</button>
        <button type="button" className="btn pri sm" disabled={busy || !value.trim()} onClick={saveName}>{busy ? "저장 중…" : "다음"}</button>
      </div>
    </> : <>
      <VoiceSettings compact />
      <div className="btn-row mt-12"><button type="button" className="btn pri sm" onClick={close}>다 했어요</button></div>
    </>}
  </div>;
}
