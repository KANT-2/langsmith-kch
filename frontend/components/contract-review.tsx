"use client";
// P0-02 놓친 권리·불리한 계약 조건 — GET /api/award/passes/{id}/contract-review · transfer-review(18, 읽기 전용).
// 계약서 문장 → 왜 확인해야 하는지 → 비교한 기준 순서로 보여요. 권리가 있다고 단정하지 않아요.
import Link from "next/link";
import { useEffect, useState } from "react";
import { EvidenceCard, Fold, Needs } from "@/components/td/flow";
import { Chip, Kv } from "@/components/td/ui";
import { award, type ContractReview, type LegalBasis, type TransferReview } from "@/lib/api";
import { installmentPrecheckLabel } from "@/lib/award";
import { missingLabel } from "@/lib/presentation";

function Basis({ list }: { list: LegalBasis[] }) {
  if (!list.length) return null;
  return <details className="rec-detail"><summary>비교한 기준 {list.length}개</summary><ul className="plain">{list.map((b) => <li key={b.article_id}><b>{b.title} {b.article}</b>
    <span className="cap"> · {b.in_force_at_as_of ? (b.verified ? "원문과 맞춰 봤어요" : "원문을 확인하지 못했어요") : "지금은 시행 중이 아니에요"}{b.effective_from ? ` · ${b.effective_from.replaceAll("-", ".")} 시행` : ""}</span></li>)}</ul></details>;
}

export function ContractReview({ passId }: { passId: string }) {
  const [d, setD] = useState<ContractReview | null>(null);
  const [tr, setTr] = useState<TransferReview | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    Promise.all([award.contractReview(passId, undefined, ac.signal), award.transferReview(passId, ac.signal).catch(() => null)])
      .then(([review, transfer]) => { if (!ac.signal.aborted) { setD(review); setTr(transfer); } }).catch(() => {});
    return () => ac.abort();
  }, [passId]);
  if (!d) return null;
  const bad = d.unfavorable_conditions, ins = d.installment_defense;
  const found = d.topics.filter((t) => t.contract_found), none = d.topics.filter((t) => !t.contract_found);
  const more = [...new Set([...d.needs_more_info, ...ins.needs_more_info])];
  return <>
    <Fold title="내게 불리한 조건이 있나요?" sub={bad.length ? `확인할 조건 ${bad.length}개를 찾았어요` : "계약서에서 찾은 불리한 조건이 없어요"}>
      {bad.map((f) => <EvidenceCard key={f.flag_id} source={f.clause_title} where="계약서" status={<Chip tone="amber">{f.label}</Chip>} quote={f.quote}>
        <p className="p mt-8">{f.reason}</p><p className="cap mt-4">{f.uncertainty}</p><Basis list={f.basis} /></EvidenceCard>)}
      {!bad.length && <p className="sub">자주 문제가 되는 표현만 찾아봤어요. 계약서 원문도 꼭 직접 읽어 주세요.</p>}
      <h3 className="lbl-s">계약서에 적혀 있는 것</h3>
      {found.length ? found.map((t) => <div className="ev" key={t.topic}><b>{t.label}</b><p className="sub mt-4">{t.contract_clauses.map((c) => c.title).join(", ")}</p><Basis list={t.basis} /></div>) : <p className="sub">저장한 조항이 없어요.</p>}
      {none.length > 0 && <><h3 className="lbl-s">계약서에 없는 것</h3><p className="sub">{none.map((t) => t.label).join(", ")}. 센터에 직접 물어봐야 해요.</p></>}
      <h3 className="lbl-s">카드 할부로 냈다면</h3>
      <Kv k="할부 항변권" v={installmentPrecheckLabel(ins.precheck)} small="서비스를 못 받을 때 남은 할부금을 내지 않겠다고 카드사에 말하는 권리" />
      <Basis list={ins.basis} />
      {more.length > 0 && <><h3 className="lbl-s">더 확인하면 좋은 것</h3><Needs items={more.map(missingLabel)} /></>}
      <p className="cap mt-12">계약서와 기준을 나란히 보여 드릴 뿐이에요. 법적 판단이 아니에요.</p>
    </Fold>
    {tr && <Fold title="다른 사람에게 넘길 수 있나요?" sub={tr.checklist.find(x => x.id === "contract_allows")?.note ?? "개인 간 양도 조건을 확인해 주세요"}>
      <Link className="btn sec" href={'/transfers?pass=' + encodeURIComponent(passId)}>이 이용권 넘기기 전에 확인하기</Link>
      {tr.checklist.map((x) => <div className="ev" key={x.id}><p className="p">{x.question}</p>
        <p className="sub mt-4"><b>{x.answer_from_record === true ? "네" : x.answer_from_record === false ? x.id === "contract_allows" ? "양도 제한 문구가 있어요" : "확인되지 않았어요" : "직접 확인해 주세요"}</b>{x.evidence ? ` · ${x.evidence}` : ""}</p></div>)}
      <p className="cap mt-12">내 계약서만 읽어 봤어요. 살 사람을 찾거나 거래를 이어 주지는 않아요.</p>
    </Fold>}
  </>;
}
