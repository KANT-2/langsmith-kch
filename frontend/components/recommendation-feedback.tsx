"use client";
// P0-06 결과 기반 개인화 — /api/award/passes/{id}/recommendations · feedback · personalization.
// 피드백은 추천 문구에만 반영되고 사건 판단·금액은 바꾸지 않는다.
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Chip } from "@/components/td/ui";
import { award, errorMessage, type PersonalizationSummary, type RecommendationItem } from "@/lib/api";

export function RecommendationFeedback({ passId }: { passId: string }) {
  const [items, setItems] = useState<RecommendationItem[]>([]);
  const [summary, setSummary] = useState<PersonalizationSummary | null>(null);
  const [reason, setReason] = useState("");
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
      if (action === "rejected") setReason("");
      setMsg(action === "accepted" ? "반영했어요. 다음 추천에 참고할게요." : "같은 추천은 다시 권하지 않을게요.");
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
  return (
    <section className="card tight mt-16" aria-label="추천 피드백과 개인화">
      <div className="row between" style={{ gap: 8, flexWrap: "wrap", alignItems: "baseline" }}>
        <h3 style={{ fontSize: 15 }}>추천 피드백 · 개인화</h3>
        <button type="button" className="btn sec sm" disabled={busy === "toggle"} onClick={toggle}>
          {enabled ? "개인화 끄기" : "개인화 켜기"}
        </button>
      </div>
      <p className="cap mt-4">{summary?.note ?? "피드백은 추천 문구·순서에만 반영해요."} 지금 상태 · {enabled ? "켜짐" : "꺼짐"}</p>
      {msg && <p className="cap mt-4" role="status">{msg}</p>}
      {fail && <div className="td-err mt-8" role="alert">{fail}</div>}

      {items.length > 0 && (
        <div className="stack mt-8" style={{ gap: 8 }}>
          <input className="inp" placeholder="거절 이유 (선택)" aria-label="거절 이유" value={reason} onChange={(e) => setReason(e.target.value)} />
          {items.map((it) => (
            <div key={it.key} className="row between" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <div style={{ minWidth: 0 }}>
                <p className="sub">{it.label}</p>
                <p className="cap">{it.basis ?? it.key}{it.suppressed ? ` · ${it.suppressed_reason}` : ""}</p>
              </div>
              {it.suppressed ? (
                <Chip tone="line" sm>다시 권하지 않음</Chip>
              ) : (
                <span className="row" style={{ gap: 6 }}>
                  <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => send(it, "accepted")}>도움 됐어요</button>
                  <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => send(it, "rejected")}>다시 권하지 않기</button>
                </span>
              )}
            </div>
          ))}
        </div>
      )}

      {summary && (
        <p className="cap mt-8">
          거절·수정으로 억제된 추천 {summary.suppressed.items.length}개 · 기억 {summary.memories.total}개(확인 {summary.memories.confirmed}개) ·{" "}
          <Link href="/memory">기억 수정·삭제하기</Link>
        </p>
      )}
    </section>
  );
}
