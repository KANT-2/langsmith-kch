"use client";
// 사건 화면의 '떼돈에게 끝까지 맡기기'. 같은 사건에 진행 중인 맡긴 일이 있으면 그 화면으로 보내요(서버가 중복을 막아요).
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { errorMessage, wave, type Goal } from "@/lib/api";
import { goalStatus } from "@/lib/goal";

export function GoalEntry({ caseId }: { caseId: string }) {
  const router = useRouter();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    wave.goals(abort.signal).then((all) => setGoal(all.find((g) => g.case_ids.includes(caseId) && g.status !== "cancelled") ?? null)).catch(() => {});
    return () => abort.abort();
  }, [caseId]);
  async function start() {
    setBusy(true); setError("");
    try { const g = await wave.startGoal(caseId); router.push(`/goals/${encodeURIComponent(g.goal_id)}`); }
    catch (e) { setError(errorMessage(e)); setBusy(false); }
  }
  if (goal) return <div className="product-section"><Link className="agent-strip" href={`/goals/${encodeURIComponent(goal.goal_id)}`}>
    <span><b>떼돈이 맡은 일 · {goalStatus(goal.status).label}</b>할 일 {goal.progress.done}/{goal.progress.total} · 진행 상황 보기</span></Link></div>;
  return <div className="product-section">
    <button type="button" className="btn sec" disabled={busy} onClick={start} style={{ width: "100%" }}>{busy ? "계획 세우는 중…" : "떼돈에게 끝까지 맡기기"}</button>
    <p className="cap mt-4">환불될 때까지 예정일·입금·답장을 지켜보고, 필요한 다음 일을 준비해요. 보내기 전엔 항상 민지님 승인을 받아요.</p>
    {error && <div className="td-err mt-8" role="alert">{error}</div>}
  </div>;
}
