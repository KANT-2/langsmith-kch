"use client";

import { ProductShell } from "@/components/product-shell";
import { Failed, Loading, useServer } from "@/components/td/state";
import { LabPairs } from "@/components/lab-pairs";
import { ImpactSummary } from "@/components/impact-summary";
import { EvidenceStatusCard } from "@/components/evidence-status";
import { ConditionalScopeCard } from "@/components/conditional-scope-card";
import { request } from "@/lib/api";

type Row = {
  left: number; official: boolean; goal: string | null;
  decision: "ACTION" | "HOLD" | "SILENT"; route: string | null; reason: string;
};

const reasons: Record<string, string> = {
  succession_notice: "남은 이용권에 승계 조건이 적용돼요.",
  missing_notice_source: "센터 원문을 확인하면 다시 판단해요.",
  no_remaining_sessions: "남은 횟수가 없어 따로 알리지 않아요.",
};

export default function Lab() {
  const { data, error, reload } = useServer<{notice: string; rows: Row[]}>(
    signal => request("/api/decision-lab", {signal})
  );
  return <ProductShell current="/" back="/" title="판단 실험실">
    <p className="cap">심사용 · 민지의 가상 이용권 · Personal 규칙 판단</p>
    <h2 className="h-md mt-16">같은 공지, 다른 선택</h2>
    {error ? <Failed message={error} onRetry={reload}/> : !data ?
      <Loading>판단을 비교하고 있어요.</Loading> :
      <div className="stack mt-16" style={{gap: 12, overflowWrap: "anywhere"}}>
        <p className="sub">{data.notice}</p>
        <p className="cap">승계 공지로 분류한 뒤의 판단만 비교해요. 모델과 도구를 호출하거나 요청서를 만들지 않아요.</p>
        {data.rows.map((r,i) => <section className="card tight" key={i}>
          <p className="cap">{r.official ? "센터 공식" : "출처 미확인"} · 잔여 {r.left}회 · {r.goal === "continue_using" ? "계속 이용" : r.goal === "want_to_end" ? "종료 희망" : "선호 미확인"}</p>
          <h3 className="mt-8" style={{fontSize:16}}>{r.decision} · {r.route === "continuation_terms" ? "이용 조건 확인" : r.route === "refund_review" ? "환불 검토" : "추천 없음"}</h3>
          <p className="sub mt-8">{reasons[r.reason] ?? "추가 확인이 필요해요."}</p>
        </section>)}
        <button className="btn sec" onClick={reload}>다시 판단하기</button>
        <LabPairs />
        <ImpactSummary />
        <EvidenceStatusCard />
        <ConditionalScopeCard />
      </div>}
  </ProductShell>;
}
