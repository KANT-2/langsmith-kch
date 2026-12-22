"use client";
// 홈의 '떼돈이 맡은 일'. 끝나지 않은 일만, 서버 상태 그대로. 없으면 아무것도 보여 주지 않아요(SILENT).
import Link from "next/link";
import { useEffect, useState } from "react";
import { Chip, Face } from "@/components/td/ui";
import { wave, type Goal } from "@/lib/api";
import { goalStatus } from "@/lib/goal";

export function ActiveGoals() {
  const [goals, setGoals] = useState<Goal[]>([]);
  useEffect(() => {
    const abort = new AbortController();
    wave.goals(abort.signal).then((all) => setGoals(all.filter((g) => g.status !== "completed" && g.status !== "cancelled"))).catch(() => {});
    return () => abort.abort();
  }, []);
  if (!goals.length) return null;
  return <div className="mt-16" role="region" aria-label="떼돈이 맡은 일">
    <p className="cap" style={{ fontWeight: 700, margin: "0 4px 8px" }}>떼돈이 맡은 일</p>
    <div className="stack" style={{ gap: 8 }}>{goals.map((g) => { const st = goalStatus(g.status);
      return <Link key={g.goal_id} className="card tight press" href={`/goals/${encodeURIComponent(g.goal_id)}`}>
        <div className="row" style={{ gap: 10, alignItems: "center" }}>
          <span style={{ width: 40, height: 40, flex: "none" }}><Face k={st.face} /></span>
          <div style={{ minWidth: 0, flex: 1 }}><div className="row" style={{ gap: 6 }}><Chip tone={st.tone} sm>{st.label}</Chip><span className="cap">생략 포함 {g.progress.done}/{g.progress.total}</span></div>
            <p className="sub" style={{ marginTop: 4 }}>{g.needs_approval ? "승인을 기다리고 있어요" : g.next_check_on ? `다음 확인 ${g.next_check_on.replaceAll("-", ".")}` : st.line}</p></div>
        </div></Link>; })}</div>
  </div>;
}
