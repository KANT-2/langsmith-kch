"use client";
// N02 AI 수행 성과·사용자 업무 감소 — 실측만 집계한다. 표본이 없으면 수치를 만들지 않고 빈 상태를 보여 준다.
import { useEffect, useState } from "react";
import { Kv } from "@/components/td/ui";
import { errorMessage, p0b, type ImpactSummary as Summary } from "@/lib/api";

/** plain: 기록 화면에서는 도구 이름 없이 일상 말로만 보여요. */
export function ImpactSummary({ plain }: { plain?: boolean }) {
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
  if (plain) return s.empty_state ? <p className="sub">아직 셀 만한 일이 없어요. 일을 맡기면 여기서 볼 수 있어요.</p> : <>
    <Kv k="맡긴 일" v={`${a.tasks_tracked}건`} small={`끝난 일 ${a.tasks_completed}건`} /><Kv k="마친 단계" v={`${a.steps_done}개`} />
    <Kv k="준비한 요청서" v={`${a.drafts_prepared}건`} small={`모의 보낸 편지함 ${a.mock_outbox_items}건`} />
    <p className="cap mt-8">아낀 시간은 재지 않아서 말하지 않아요.</p></>;
  return <section className="mt-24" aria-label="AI 수행 성과 실측">
    <h3 className="h-md">AI 수행 성과 · 실측만</h3>
    {s.empty_state ? <p className="sub mt-8">{s.message}</p> : <>
      <p className="sub mt-8">맡긴 일 {a.tasks_tracked}건 중 {a.tasks_completed}건 완료 · 완료 단계 {a.steps_done}개 · 도구 호출 {a.tool_calls}회 (성공 {a.tool_success} · 실패 {a.tool_failures}) · 재계획 {a.replans}회</p>
      <p className="sub mt-8">준비한 요청서 {a.drafts_prepared}건 · 모의 보낸 편지함 {a.mock_outbox_items}건</p>
      {!s.work_reduction.available && <p className="cap mt-8">{s.work_reduction.reason}</p>}
    </>}
    <p className="cap mt-8">{s.note}</p>
  </section>;
}
