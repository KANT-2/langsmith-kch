"use client";
// N01 같은 공지·다른 사용자 판단 비교 (심사용 실험실). GET /api/decision-lab/pairs — 읽기 전용, 저장·도구 호출 없음.
import { useEffect, useState } from "react";
import { errorMessage, p0b, type DecisionPair, type DecisionPairs } from "@/lib/api";

const DEC: Record<string, string> = { ACTION: "조치 (ACTION)", HOLD: "보류 (HOLD)", SILENT: "조용히 (SILENT)" };
const ROUTE: Record<string, string> = { continuation_terms: "이용 조건 확인", refund_review: "환불 검토" };
const CHANGE: Record<string, string> = { "preference.goal": "확인한 목표", "preference.confirmed": "선호 확인 여부" };
const GOAL: Record<string, string> = { continue_using: "계속 이용", want_to_end: "이용 종료" };

function Side({ label, s }: { label: string; s: DecisionPair["left"] }) {
  return <div style={{ minWidth: 0 }}>
    <p className="cap" style={{ fontWeight: 700 }}>{label}</p>
    <p className="sub mt-8" style={{ fontWeight: 700 }}>{DEC[s.decision] ?? s.decision}</p>
    <p className="sub">{s.route ? ROUTE[s.route] ?? s.route : "추천 없음"}</p>
    <p className="cap mt-8">{s.goal ? `${GOAL[s.goal] ?? s.goal}${s.goal_confirmed ? " · 확인됨" : " · 미확인"}` : "선호 미확인"}</p>
  </div>;
}

export function LabPairs() {
  const [data, setData] = useState<DecisionPairs | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const ac = new AbortController();
    p0b.pairs(ac.signal).then(setData).catch((e) => { if (!ac.signal.aborted) setError(errorMessage(e)); });
    return () => ac.abort();
  }, []);
  if (error) return <div className="td-err mt-12" role="alert">{error}</div>;
  if (!data) return <p className="sub mt-12" role="status">같은 공지의 두 선택을 비교하고 있어요.</p>;
  return <section className="stack mt-16" style={{ gap: 12 }} aria-label="같은 공지 다른 사용자 판단 비교">
    <h3 className="h-md">같은 공지, 다른 사용자</h3>
    <p className="sub">{data.notice}</p>
    <p className="cap">합성 fixture로 이용권·공지·근거는 같고 사용자 조건 하나만 바꿔 기존 결정 함수에 넣어요. 저장·발송·알림은 0건이에요 (기록 {data.side_effects.records} · 발송함 {data.side_effects.outbox} · 알림 {data.side_effects.notifications}).</p>
    {data.pairs.map((p) => <article className="card tight" key={p.pair_id}>
      <p className="cap">{p.only_changed.length ? `바뀐 조건 · ${p.only_changed.map((c) => CHANGE[c] ?? c).join(", ")}` : "대조군 · 바뀐 조건 없음"}</p>
      <p className="sub mt-8">{p.description}</p>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))", gap: 12, marginTop: 12 }}>
        <Side label="왼쪽" s={p.left} />
        <Side label="오른쪽" s={p.right} />
      </div>
      <p className="cap mt-12">같은 근거 {p.same_evidence ? "맞음" : "다름"} · 같은 입력 {p.same_input ? "맞음" : "다름"} · 결과 {p.outcome_differs ? "달라짐" : "같음"} · 기대값 대조 {p.matches_expected ? "통과" : "불일치"}</p>
    </article>)}
  </section>;
}
