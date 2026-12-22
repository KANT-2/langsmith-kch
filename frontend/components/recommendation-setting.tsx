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
  return <>
    <div className="tgl"><span className="t"><b id="rec-l">맞춤 추천</b><span>{enabled ? `내 이용 목표에 맞는 제안을 보여 줘요${explicit ? "" : " · 기본값"}` : "제안만 숨겨요. 확인 결과와 요청서는 그대로예요"}</span></span>
      <button type="button" role="switch" className="switch" aria-checked={enabled} aria-labelledby="rec-l" disabled={busy} onClick={() => toggle(!enabled)} /></div>
    {msg && <p className="cap" role="status">{msg}</p>}
    {fail && <div className="td-err mt-8" role="alert">{fail}</div>}
  </>;
}
