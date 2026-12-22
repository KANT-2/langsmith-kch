"use client";
// 사건 화면의 '떼돈에게 끝까지 맡기기'. 같은 사건에 진행 중인 맡긴 일이 있으면 그 화면으로 보내요(서버가 중복을 막아요).
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { RowLink } from "@/components/td/flow";
import { TdIcon } from "@/components/td/icon";
import { Button, Sheet } from "@/components/ui";
import { formatDate } from "@/lib/copy";
import { request, errorMessage, wave, type Goal } from "@/lib/api";
import { goalStatus } from "@/lib/goal";

export function GoalEntry({ caseId }: { caseId: string }) {
  const router = useRouter();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [open, setOpen] = useState(false);
  const [review, setReview] = useState(false);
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
  if (goal) return <RowLink href={`/goals/${encodeURIComponent(goal.goal_id)}`} title="떼돈이 맡은 일" sub={goal.next_check_on ? `다음 확인 ${formatDate(goal.next_check_on)}` : "끝낸 일과 다음 일을 볼 수 있어요"} end={goalStatus(goal.status).label} />;
  return <>
    <button type="button" className="rowlink" onClick={() => setOpen(true)}><span className="t"><b>떼돈에게 끝까지 맡기기</b><span>답변과 입금 확인까지 이어서 챙겨요</span></span><TdIcon name="right" /></button>
    <div className="sj"><Sheet open={open} title="환불 끝까지 맡길까요?" onClose={() => { if (!busy) setOpen(false); }}
      footer={<><Button variant="outline" disabled={busy} onClick={() => setOpen(false)}>돌아가기</Button><Button disabled={busy} onClick={start}>{busy ? "계획 세우는 중…" : review ? "멈춘 채로 맡기기" : "맡기기"}</Button></>}>
      <div className="td"><h3 className="lbl-s" style={{ marginTop: 0 }}>떼돈이 하는 일</h3>
        <ul className="plain"><li>계약서와 결제 내용 읽기</li><li>요청서 초안 준비하기</li><li>약속한 날 입금됐는지 여쭤보기</li><li>안 됐으면 다음 요청서 준비하기</li></ul>
        <h3 className="lbl-s">하지 않는 일</h3><ul className="plain"><li>승인 없이 보내기</li><li>계좌 조회나 송금</li></ul>
        <label className="row mt-12" style={{ minHeight: 44, fontSize: 15 }}><input type="checkbox" style={{ width: 20, height: 20 }} checked={review} onChange={e => setReview(e.target.checked)} />시작하기 전에 맡길 범위를 먼저 고를래요</label>
        {error && <div className="td-err mt-8" role="alert">{error}</div>}</div>
    </Sheet></div>
  </>;
}
