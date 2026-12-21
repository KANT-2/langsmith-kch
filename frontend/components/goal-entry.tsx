"use client";
// 사건 화면의 '떼돈에게 끝까지 맡기기'. 같은 사건에 진행 중인 맡긴 일이 있으면 그 화면으로 보내요(서버가 중복을 막아요).
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { request, errorMessage, wave, type Goal } from "@/lib/api";
import { goalStatus } from "@/lib/goal";

export function GoalEntry({ caseId }: { caseId: string }) {
  const router = useRouter();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [review,setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    wave.goals(abort.signal).then((all) => setGoal(all.find((g) => g.case_ids.includes(caseId) && g.status !== "cancelled") ?? null)).catch(() => {});
    return () => abort.abort();
  }, [caseId]);
  async function start() {
    setBusy(true); setError("");
    try { const g = review ? await request<Goal>("/api/goals",{method:"POST",body:JSON.stringify({case_id:caseId,start_paused:true})}) : await wave.startGoal(caseId); router.push(`/goals/${encodeURIComponent(g.goal_id)}`); }
    catch (e) { setError(errorMessage(e)); setBusy(false); }
  }
  if (goal) return <div className="product-section"><Link className="agent-strip" href={`/goals/${encodeURIComponent(goal.goal_id)}`}>
    <span><b>떼돈이 맡은 일 · {goalStatus(goal.status).label}</b>생략 포함 {goal.progress.done}/{goal.progress.total} · 진행 상황 보기</span></Link></div>;
  return <div className="product-section">
    <label className="sub" style={{display:"flex",alignItems:"center",gap:8,minHeight:44}}><input type="checkbox" checked={review} onChange={e=>setReview(e.target.checked)}/>첫 실행 전에 위임 범위 확인하기</label>
    <button type="button" className="btn sec" disabled={busy} onClick={start} style={{ width: "100%" }}>{busy ? "계획 세우는 중…" : review ? "멈춘 상태로 맡기기" : "떼돈에게 끝까지 맡기기"}</button>
    <p className="cap mt-4">기록한 예정일과 입금 내역을 확인하고 다음 요청서를 준비해요. 모의 발송은 직접 승인해야 해요.</p>
    {error && <div className="td-err mt-8" role="alert">{error}</div>}
  </div>;
}
