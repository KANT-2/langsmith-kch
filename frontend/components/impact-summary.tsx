"use client";
// N02 AI 수행 성과·사용자 업무 감소 — 실측만 집계한다. 표본이 없으면 수치를 만들지 않고 빈 상태를 보여 준다.
import { useEffect, useState } from "react";
import { errorMessage, p0b, type ImpactSummary as Summary } from "@/lib/api";

export function ImpactSummary() {
  const [s, setS] = useState<Summary | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const ac = new AbortController();
    p0b.impact(ac.signal).then(setS).catch((e) => { if (!ac.signal.aborted) setError(errorMessage(e)); });
    return () => ac.abort();
  }, []);
  if (error) return <div className="td-err mt-12" role="alert">{error}</div>;
  if (!s) return <p className="sub mt-12" role="status">실측 기록을 세고 있어요.</p>;
  const a = s.ai_observed;
  return <section className="card tight mt-16" aria-label="AI 수행 성과 실측">
    <h3 style={{ fontSize: 16 }}>AI 수행 성과 · 실측만</h3>
    {s.empty_state ? <p className="sub mt-8">{s.message}</p> : <>
      <p className="sub mt-8">맡긴 일 {a.tasks_tracked}건 중 {a.tasks_completed}건 완료 · 완료 단계 {a.steps_done}개 · 도구 호출 {a.tool_calls}회 (성공 {a.tool_success} · 실패 {a.tool_failures}) · 재계획 {a.replans}회</p>
      <p className="sub mt-8">준비한 요청서 {a.drafts_prepared}건 · 모의 보낸 편지함 {a.mock_outbox_items}건</p>
      {!s.work_reduction.available && <p className="cap mt-8">{s.work_reduction.reason}</p>}
    </>}
    <p className="cap mt-8">{s.note}</p>
  </section>;
}
