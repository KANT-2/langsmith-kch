"use client";
// P0-02 놓친 권리·불리한 계약 조건 발견 — GET /api/award/passes/{id}/contract-review · transfer-review(18, 읽기 전용).
import { useEffect, useState } from "react";
import { Chip } from "@/components/td/ui";
import { award, type ContractReview, type LegalBasis, type TransferReview } from "@/lib/api";
import { installmentPrecheckLabel } from "@/lib/award";

function BasisLine({ b }: { b: LegalBasis }) {
  return (
    <li className="cap">
      <b>{b.title} {b.article}</b>
      {b.heading ? ` · ${b.heading}` : ""}
      {b.effective_from ? ` · 시행 ${b.effective_from}` : ""}
      {" · "}
      {b.in_force_at_as_of ? (b.verified ? "원문 대조 확인" : "원문 대조 확인 못 함") : "기준일 현재 시행 전·종료·폐지"}
    </li>
  );
}

export function ContractReview({ passId }: { passId: string }) {
  const [d, setD] = useState<ContractReview | null>(null);
  const [tr, setTr] = useState<TransferReview | null>(null);
  const [gone, setGone] = useState(false);
  useEffect(() => {
    const ac = new AbortController();
    Promise.all([
      award.contractReview(passId, undefined, ac.signal),
      award.transferReview(passId, ac.signal).catch(() => null),
    ])
      .then(([review, transfer]) => { if (!ac.signal.aborted) { setD(review); setTr(transfer); } })
      .catch((e) => { if (!(e instanceof DOMException && e.name === "AbortError")) setGone(true); });
    return () => ac.abort();
  }, [passId]);
  if (gone || !d) return null;
  const ins = d.installment_defense;
  return (
    <section className="card tight mt-16" aria-label="놓친 권리와 불리한 계약 조건">
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <h3 style={{ fontSize: 15 }}>놓친 권리 · 불리한 계약 조건</h3>
        <Chip tone="line" sm>기준일 {d.as_of}</Chip>
      </div>
      <p className="cap mt-4">{d.disclaimer}</p>

      {d.unfavorable_conditions.length > 0 ? (
        <div className="stack mt-12" style={{ gap: 8 }}>
          {d.unfavorable_conditions.map((f) => (
            <details key={f.flag_id} className="card tight" style={{ margin: 0 }}>
              <summary style={{ cursor: "pointer" }}>
                <Chip tone="amber" sm>{f.label}</Chip> <b style={{ fontSize: 14 }}>{f.reason}</b>
              </summary>
              <p className="sub mt-8">“{f.quote}”</p>
              <p className="cap mt-4">조항 {f.clause_id} · {f.clause_title}</p>
              <p className="cap mt-4">{f.uncertainty}</p>
              {f.basis.length > 0 && (
                <ul className="cap mt-4" style={{ paddingLeft: 18 }}>
                  {f.basis.map((b) => <BasisLine key={b.article_id} b={b} />)}
                </ul>
              )}
            </details>
          ))}
        </div>
      ) : (
        <p className="cap mt-8">패턴으로 확인된 불리한 조건이 없어요. 조항 원문은 그대로 확인해 주세요.</p>
      )}

      <details className="mt-12">
        <summary className="cap" style={{ cursor: "pointer", fontWeight: 700 }}>주제별 조항·법령 비교</summary>
        <div className="stack mt-8" style={{ gap: 8 }}>
          {d.topics.map((t) => (
            <div key={t.topic}>
              <p className="sub">
                <b>{t.label}</b> · {t.contract_found ? `계약서 조항 ${t.contract_clauses.length}개` : "계약서에서 못 찾음"}
                {!t.contract_found && t.basis.length > 0 ? ` · 비교할 기준 ${t.basis.length}개` : ""}
              </p>
              <p className="cap">{t.assessment}</p>
              {t.contract_clauses.length > 0 && (
                <p className="cap">조항 · {t.contract_clauses.map((c) => `${c.clause_id} ${c.title}`).join(", ")}</p>
              )}
              {t.basis.length > 0 && (
                <ul className="cap" style={{ paddingLeft: 18 }}>
                  {t.basis.map((b) => <BasisLine key={b.article_id} b={b} />)}
                </ul>
              )}
            </div>
          ))}
        </div>
      </details>

      <div className="card tight mt-12" style={{ margin: 0 }}>
        <p className="cap">할부 항변권 · 분쟁 경로 — 가능성 검토</p>
        <p className="sub mt-4"><b>{ins.title}</b></p>
        <p className="cap mt-4">
          {installmentPrecheckLabel(ins.precheck)}
          {ins.claimable === null ? " · 권리 성립을 단정하지 않음" : ""}
        </p>
        <p className="cap mt-4">{ins.assertion}</p>
        {ins.needs_more_info.length > 0 && (
          <ul className="cap mt-4" style={{ paddingLeft: 18 }}>
            {ins.needs_more_info.map((x) => <li key={x}>{x}</li>)}
          </ul>
        )}
        {ins.uncertainty.length > 0 && (
          <ul className="cap mt-4" style={{ paddingLeft: 18 }}>
            {ins.uncertainty.map((x) => <li key={x}>{x}</li>)}
          </ul>
        )}
        <details className="mt-8">
          <summary className="cap" style={{ cursor: "pointer" }}>근거 조문 {ins.basis.length}개 보기</summary>
          <ul className="cap" style={{ paddingLeft: 18 }}>
            {ins.basis.map((b) => <BasisLine key={b.article_id} b={b} />)}
          </ul>
        </details>
        {d.dispute_paths.routes.length > 0 && (
          <p className="cap mt-8">
            분쟁 경로 · {d.dispute_paths.routes.map((r) => `${r.title}${r.available ? "" : " (지금은 어려움)"}`).join(" / ")}
          </p>
        )}
        {d.dispute_paths.note && <p className="cap mt-4">{d.dispute_paths.note}</p>}
      </div>

      {d.needs_more_info.length > 0 && (
        <div className="mt-12">
          <p className="cap" style={{ fontWeight: 700 }}>더 확인할 것</p>
          <ul className="cap" style={{ paddingLeft: 18 }}>
            {d.needs_more_info.map((x) => <li key={x}>{x}</li>)}
          </ul>
        </div>
      )}

      {tr && (
        <details className="mt-12">
          <summary className="cap" style={{ cursor: "pointer", fontWeight: 700 }}>
            18 · 양도 가능성 읽기 전용 검토 {tr.transfer_clause_found ? "(계약서 양도 조항 있음)" : "(양도 조항 못 찾음)"}
          </summary>
          <p className="cap mt-4">{tr.disclaimer}</p>
          <ul className="cap mt-4" style={{ paddingLeft: 18 }}>
            {tr.checklist.map((x) => (
              <li key={x.id}>
                <b>{x.question}</b>{" "}
                {x.answer_from_record === true ? "확인됨" : x.answer_from_record === false ? "계약서에 없음" : "확인 필요"}
                {x.evidence ? ` — ${x.evidence}` : ""}{x.note ? ` (${x.note})` : ""}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
