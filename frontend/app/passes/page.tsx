"use client";
// A1 내 약속 (v1.5). 이용권 /api/passes + 빌려준 돈 /api/loans. 운영 종료·보류 표시는 /api/cases 판단 결과.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { PassPortfolio } from "@/components/pass-portfolio";
import { TdIcon } from "@/components/td/icon";
import { LoanCard, PassCard } from "@/components/td/promise-card";
import { Li, Peek, SecT } from "@/components/td/ui";
import { api, errorMessage, v15, type LoanView } from "@/lib/api";
import type { Case, Pass } from "@/lib/types";

type F = "all" | "need" | "use" | "done";
export default function Passes() {
  const [data, setData] = useState<{ passes: Pass[]; loans: LoanView[]; cases: Case[] } | null>(null);
  const [error, setError] = useState("");
  const [f, setF] = useState<F>("all");
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([api.passes(abort.signal), v15.loans(abort.signal), v15.cases(abort.signal)])
      .then(([passes, loans, cases]) => { if (!abort.signal.aborted) setData({ passes, loans, cases }); })
      .catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, []);
  const plus = <Link className="ib" href="/register" aria-label="약속 등록"><TdIcon name="plus" /></Link>;
  if (error) return <ProductShell current="/passes" title="내 약속" action={plus}><div className="td-err" role="alert">{error}</div></ProductShell>;
  if (!data) return <ProductShell current="/passes" title="내 약속" action={plus}><p className="sub" role="status">약속을 불러오고 있어요.</p></ProductShell>;
  const latest = data.cases.filter(c => !data.cases.some(o => o.supersedes_case_id === c.case_id));
  const alertOf = (p: Pass) => data.cases.some(c => c.pass_id === p.pass_id && c.classification?.notice_type === "closure") ? "closure" as const
    : latest.some(c => c.pass_id === p.pass_id && c.decision === "HOLD") ? "hold" as const : undefined;
  const need = [...data.passes.filter(p => alertOf(p)).map(p => ({ k: p.pass_id, el: <PassCard key={p.pass_id} p={p} alert={alertOf(p)} /> })),
    ...data.loans.filter(l => l.loan.status === "active" || l.loan.status === "pending_review").map(l => ({ k: l.loan.loan_id, el: <LoanCard key={l.loan.loan_id} v={l} /> }))];
  const use = data.passes.filter(p => !alertOf(p));
  const done = data.loans.filter(l => l.loan.status === "completed");
  const count = need.length + use.length + done.length;
  return <ProductShell current="/passes" title="내 약속" action={plus}>
    <PassPortfolio />
    <div className="filters" role="group" aria-label="약속 거르기">
      {([["all", `전체 ${count}`], ["need", `확인 필요 ${need.length}`], ["use", `이용 중 ${use.length}`], ["done", `완료 ${done.length}`]] as [F, string][])
        .map(([v, l]) => <button key={v} type="button" aria-pressed={f === v} onClick={() => setF(v)}>{l}</button>)}
    </div>
    {(f === "all" || f === "need") && need.length > 0 && <div className="peek-wrap"><Peek k="E04" pos="tr" /><div className="stack">{need.map(x => x.el)}</div></div>}
    {(f === "all" || f === "use") && use.length > 0 && <><SecT title="이용 중" /><div className="stack">{use.map(p => <PassCard key={p.pass_id} p={p} />)}</div></>}
    {(f === "all" || f === "done") && done.length > 0 && <><SecT title="완료" /><div className="stack">{done.map(l => <LoanCard key={l.loan.loan_id} v={l} />)}</div></>}
    {!count && <p className="td-empty">등록된 약속이 없어요.</p>}
    <div className="list mt-24"><Li icon="cal" title="환불 달력" sub="돌려받을 돈을 날짜별 장부로 봐요" href="/refunds" /></div>
    <Link className="btn ghost mt-24" href="/register"><TdIcon name="plus" />약속 등록하기</Link>
  </ProductShell>;
}
