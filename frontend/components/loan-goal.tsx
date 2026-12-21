"use client";
// 차용 장기 목표(05-07): '빌려준 돈 끝까지 받기' 맡기기·진행·취소. 완료는 서버의 양측 확인 완료 판정만.
import { useEffect, useState } from "react";
import { request } from "@/lib/api";

type Step = { kind: string; title: string; status: string; result: Record<string, unknown> };
type LG = { goal_id: string; loan_id: string; status: string; plan_version: number; next_check_on: string | null; steps: Step[]; replan_reasons: { reason: string }[] };
const STATUS: Record<string, string> = { running: "진행 중", waiting_external: "기다리는 중", partial: "일부 받음", on_hold: "확인 필요", completed: "끝났어요", cancelled: "취소됨" };
const STEP: Record<string, string> = { done: "완료", waiting_external: "기다림", blocked: "멈춤", pending: "대기" };

export function LoanGoal({ loanId, onChange }: { loanId: string; onChange?: () => void }) {
  const [g, setG] = useState<LG | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    const ac = new AbortController();
    request<LG[]>("/api/loan-goals", { signal: ac.signal }).then((all) => setG(all.find((x) => x.loan_id === loanId && x.status !== "cancelled") ?? null)).catch(() => {});
    return () => ac.abort();
  }, [loanId]);
  async function go(path: string, body?: unknown) {
    setBusy(true); setErr("");
    try { setG(await request<LG>(path, { method: "POST", ...(body ? { body: JSON.stringify(body) } : {}) })); onChange?.(); }
    catch (e) { setErr(e instanceof Error ? e.message : "다시 시도해 주세요"); } finally { setBusy(false); }
  }
  if (!g) return <div className="card tight mt-12">
    <b>빌려준 돈, 끝까지 챙길까요?</b><p className="cap mt-8">상환 기한·부분 상환·양측 확인까지 지켜보고, 바뀌면 계획을 다시 세워요. 보내는 문구는 늘 승인 뒤에만 저장해요.</p>
    <button type="button" className="btn pri sm mt-12" disabled={busy} onClick={() => go("/api/loan-goals", { loan_id: loanId })}>{busy ? "맡기는 중…" : "끝까지 맡기기"}</button>
    {err && <p className="td-err mt-8" role="alert">{err}</p>}
  </div>;
  const final = g.status === "completed" || g.status === "cancelled";
  return <div className="card tight mt-12" aria-label="맡긴 일">
    <b>맡긴 일 · {STATUS[g.status] ?? g.status}</b>
    <p className="cap mt-8">계획 {g.plan_version}판{g.next_check_on ? ` · 다음 확인 ${g.next_check_on.replaceAll("-", ".")}` : ""}</p>
    <ul className="cap" style={{ paddingLeft: 18 }}>{g.steps.map((s) => <li key={s.kind}>{s.title} — {STEP[s.status] ?? s.status}{typeof s.result.need === "string" ? ` (${s.result.need})` : ""}</li>)}</ul>
    {g.replan_reasons.length > 0 && <p className="cap mt-8">최근 계획 변경: {g.replan_reasons[g.replan_reasons.length - 1].reason}</p>}
    {!final && <div className="btn-row mt-12">
      <button type="button" className="btn sec sm" disabled={busy} onClick={() => window.confirm("맡긴 일을 취소할까요?") && go(`/api/loan-goals/${encodeURIComponent(g.goal_id)}/cancel`)}>맡긴 일 취소</button>
      <button type="button" className="btn pri sm" disabled={busy} onClick={() => go(`/api/loan-goals/${encodeURIComponent(g.goal_id)}/advance`)}>{busy ? "확인 중…" : "지금 다시 확인"}</button>
    </div>}
    {err && <p className="td-err mt-8" role="alert">{err}</p>}
  </div>;
}
