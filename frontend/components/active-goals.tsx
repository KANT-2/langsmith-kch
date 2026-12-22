"use client";
// 떼돈에게 화면의 맡긴 일 목록. 끝나지 않은 일만, 서버 상태 그대로. 없으면 아무것도 보여 주지 않아요(SILENT).
import { useEffect, useState } from "react";
import { RowLink } from "@/components/td/flow";
import { request, wave, type Goal } from "@/lib/api";
import { formatDate } from "@/lib/copy";
import { goalStatus } from "@/lib/goal";

type LoanGoal = { goal_id: string; loan_id: string; title: string; status: string; next_check_on: string | null };

export function ActiveGoals() {
  const [goals, setGoals] = useState<Goal[]>([]);
  const [loans, setLoans] = useState<LoanGoal[]>([]);
  useEffect(() => {
    const abort = new AbortController();
    wave.goals(abort.signal).then((all) => setGoals(all.filter((g) => g.status !== "completed" && g.status !== "cancelled"))).catch(() => {});
    request<LoanGoal[]>("/api/loan-goals", { signal: abort.signal }).then((all) => setLoans(all.filter((g) => g.status !== "completed" && g.status !== "cancelled"))).catch(() => {});
    return () => abort.abort();
  }, []);
  if (!goals.length && !loans.length) return null;
  return <section id="goals" aria-label="맡긴 일"><h2 className="lbl-s" style={{ marginTop: 0 }}>맡긴 일 {goals.length + loans.length}개</h2>
    {goals.map((g) => { const st = goalStatus(g.status);
      return <RowLink key={g.goal_id} href={`/goals/${encodeURIComponent(g.goal_id)}`} title={g.title} end={st.label}
        sub={g.needs_approval ? "요청서를 보고 승인해 주세요" : g.next_check_on ? `다음 확인 ${formatDate(g.next_check_on)}` : st.line} />; })}
    {loans.map((g) => <RowLink key={g.goal_id} href={`/loans/${encodeURIComponent(g.loan_id)}`} title={g.title} end={goalStatus(g.status).label} sub={g.next_check_on ? `다음 확인 ${formatDate(g.next_check_on)}` : "약속한 날과 받은 돈을 챙겨요"} />)}
  </section>;
}
