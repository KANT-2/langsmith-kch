"use client";
// P0-06 결과 기반 개인화 — /api/award/passes/{id}/recommendations · feedback · personalization.
// 피드백은 추천 문구에만 반영되고 사건 판단·금액은 바꾸지 않는다.
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Fold } from "@/components/td/flow";
import { award, errorMessage, type PersonalizationSummary, type RecommendationItem } from "@/lib/api";

export function RecommendationFeedback({ passId }: { passId: string }) {
  const [items, setItems] = useState<RecommendationItem[]>([]);
  const [summary, setSummary] = useState<PersonalizationSummary | null>(null);
  const [reason, setReason] = useState("");
  const [no, setNo] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [fail, setFail] = useState("");
  const [msg, setMsg] = useState("");

  const reload = useCallback(async () => {
    try {
      const [recs, pers] = await Promise.all([award.recommendations(passId), award.personalization(passId)]);
      setItems(recs.items); setSummary(pers);
    } catch { /* 없으면 조용히 빠진다 */ }
  }, [passId]);
  useEffect(() => {
    const ac = new AbortController();
    Promise.all([award.recommendations(passId, ac.signal), award.personalization(passId, ac.signal)])
      .then(([recs, pers]) => { if (!ac.signal.aborted) { setItems(recs.items); setSummary(pers); } })
      .catch(() => { /* 없으면 조용히 빠진다 */ });
    return () => ac.abort();
  }, [passId]);

  async function send(item: RecommendationItem, action: "accepted" | "rejected") {
    setBusy(item.key + action); setFail(""); setMsg("");
    try {
      await award.feedback({ target_kind: "recommendation", recommendation_key: item.key, target_id: item.key, action, reason: action === "rejected" ? reason || undefined : undefined, pass_id: passId });
      setReason(""); setNo(null);
      setMsg(action === "accepted" ? "고마워요. 다음 제안에 참고할게요." : "이제 이 제안은 권하지 않을게요.");
      await reload();
    } catch (e) { setFail(errorMessage(e)); }
    finally { setBusy(null); }
  }

  async function toggle() {
    if (!summary) return;
    setBusy("toggle"); setFail("");
    try { await award.setPersonalization(!summary.setting.enabled); await reload(); }
    catch (e) { setFail(errorMessage(e)); }
    finally { setBusy(null); }
  }

  if (!summary && items.length === 0) return null;
  const enabled = summary?.setting.enabled ?? true;
  const live = items.filter((x) => !x.suppressed), hidden = items.filter((x) => x.suppressed);
  return <Fold title="이런 건 확인해 보셨나요?" sub={!enabled ? "의견을 참고하지 않고 보여 줘요" : live.length ? `떼돈의 제안 ${live.length}개` : "지금은 새로 권할 것이 없어요"}>
    {live.map((it) => <div key={it.key} className="ev"><p className="p">{it.label}</p>
      {no === it.key ? <div className="field mt-8"><label htmlFor={`why-${it.key}`}>이유가 있나요? <span className="dim">(안 적어도 돼요)</span></label>
        <input id={`why-${it.key}`} className="inp" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
        <div className="btn-row mt-8"><button type="button" className="btn sec sm" disabled={!!busy} onClick={() => { setNo(null); setReason(""); }}>돌아가기</button>
          <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => send(it, "rejected")}>그만 권하기</button></div></div>
        : <div className="btn-row mt-8"><button type="button" className="btn sec sm" disabled={!!busy} aria-label={`도움 됐어요: ${it.label}`} onClick={() => send(it, "accepted")}>도움 됐어요</button>
          <button type="button" className="btn text sm" disabled={!!busy} aria-label={`그만 권하기: ${it.label}`} onClick={() => { setNo(it.key); setReason(""); }}>그만 권하기</button></div>}
    </div>)}
    {hidden.length > 0 && <p className="sub mt-12">더 권하지 않는 제안 {hidden.length}개 · {hidden.map((x) => x.label).join(", ")}</p>}
    {msg && <p className="sub mt-8" role="status">{msg}</p>}
    {fail && <div className="td-err mt-8" role="alert">{fail}</div>}
    <div className="tgl mt-12"><span className="t"><b id="pers-l">내 의견 참고하기</b><span>제안을 고를 때만 써요. 확인 결과와 금액은 바뀌지 않아요.</span></span>
      <button type="button" role="switch" className="switch" aria-checked={enabled} aria-labelledby="pers-l" disabled={!!busy || !summary} onClick={toggle} /></div>
    <Link className="link" href="/memory">떼돈이 기억하는 것 보기</Link>
  </Fold>;
}
