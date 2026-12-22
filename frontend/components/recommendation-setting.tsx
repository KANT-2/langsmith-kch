"use client";
// 03-10 추천 끄기 — 설정을 끄면 추천 문구만 숨기고 판단·경로는 그대로 둔다. GET·PUT /api/recommendations/setting.
import { useEffect, useState } from "react";
import { errorMessage, p0b } from "@/lib/api";

export function RecommendationSetting() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [explicit, setExplicit] = useState(false);
  const [msg, setMsg] = useState("");
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const ac = new AbortController();
    p0b.recommendationSetting(ac.signal).then((r) => { setEnabled(r.enabled); setExplicit(r.explicit); }).catch(() => setEnabled(null));
    return () => ac.abort();
  }, []);
  async function toggle(next: boolean) {
    setBusy(true); setMsg(""); setFail("");
    try {
      const r = await p0b.setRecommendationEnabled(next);
      setEnabled(r.enabled); setExplicit(r.explicit);
      setMsg(r.enabled ? "추천을 다시 켰어요." : "추천을 껐어요. 판단과 경로 안내는 그대로 보여요.");
    } catch (e) { setFail(errorMessage(e)); } finally { setBusy(false); }
  }
  if (enabled === null) return null;
  return <div className="card tight mt-12">
    <div className="row between" style={{ gap: 12 }}>
      <div style={{ minWidth: 0 }}><b style={{ fontSize: 15 }}>맞춤 추천 보여 주기</b>
        <p className="cap mt-4">{enabled ? "이용권 목표에 맞는 추천을 보여 줘요." : "추천 문구를 숨기고 있어요. 판단(조치·보류·조용히)과 경로는 그대로예요."}{explicit ? "" : " (아직 직접 바꾸지 않음)"}</p></div>
      <button type="button" className="btn sec sm" disabled={busy} aria-pressed={enabled} onClick={() => toggle(!enabled)}>{enabled ? "끄기" : "켜기"}</button>
    </div>
    {msg && <p className="cap mt-8" role="status">{msg}</p>}
    {fail && <div className="td-err mt-8" role="alert">{fail}</div>}
  </div>;
}
