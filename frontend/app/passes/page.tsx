"use client";
// A1 내 약속 (v1.5). 이용권 /api/passes + 빌려준 돈 /api/loans. 운영 종료·보류·환불 상태는 lib/pass-alert가 정해요.
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { PassPortfolio } from "@/components/pass-portfolio";
import { TdIcon } from "@/components/td/icon";
import { Loading } from "@/components/td/state";
import { closingChip, closingOf } from "@/lib/closing";
import { LoanCard, PassCard } from "@/components/td/promise-card";
import { RowLink, State } from "@/components/td/flow";
import { SecT } from "@/components/td/ui";
import { api, errorMessage, v15, wave, type LoanView, type RefundCheck } from "@/lib/api";
import { passAlert } from "@/lib/pass-alert";
import type { Case, Pass } from "@/lib/types";

type F = "all" | "need" | "use" | "done";
export default function Page() { return <Suspense><Passes /></Suspense>; }

function Passes() {
  const [data, setData] = useState<{ passes: Pass[]; loans: LoanView[]; cases: Case[]; refunds: RefundCheck[] } | null>(null);
  const [error, setError] = useState("");
  const router = useRouter();
  // 거르기는 주소(?f=)에 남겨서 상세에 다녀와도 그대로예요.
  const q = useSearchParams().get("f");
  const f: F = q === "need" || q === "use" || q === "done" ? q : "all";
  const setF = (v: F) => router.replace(v === "all" ? "/passes" : `/passes?f=${v}`, { scroll: false });
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([api.passes(abort.signal), v15.loans(abort.signal), v15.cases(abort.signal),
      // 환불 기록만 못 읽었을 때는 목록을 막지 않고 '운영 종료'로 보여 줘요.
      wave.refundChecks(abort.signal).then(r => r.checks).catch(() => [] as RefundCheck[])])
      .then(([passes, loans, cases, refunds]) => { if (!abort.signal.aborted) setData({ passes, loans, cases, refunds }); })
      .catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, []);
  const plus = <Link className="ib" href="/register" aria-label="약속 등록"><TdIcon name="plus" /></Link>;
  if (error) return <ProductShell current="/passes" title="내 약속" action={plus}><State face="E14" title="약속을 불러오지 못했어요" alert action={<button type="button" className="btn pri" onClick={() => window.location.reload()}>다시 불러오기</button>}>{error}</State><div className="mt-16"><RowLink href="/transfers" title="이용권 양도·양수" sub="넘기거나 넘겨받기 전에 조건을 확인해요" /></div></ProductShell>;
  if (!data) return <ProductShell current="/passes" title="내 약속" action={plus}><Loading>약속을 불러오고 있어요.</Loading></ProductShell>;
  // 오늘은 한국 날짜 기준이에요.
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });
  const alertOf = (p: Pass) => passAlert(p, data.cases, data.refunds, today);
  const refunded = (p: Pass) => alertOf(p)?.kind === "refunded";
  const watching = (p: Pass) => !!alertOf(p) && !refunded(p);
  const need = [...data.passes.filter(watching).map(p => ({ k: p.pass_id, el: <PassCard key={p.pass_id} p={p} alert={alertOf(p)} closing={closingChip(closingOf(data.cases.filter(c => c.pass_id === p.pass_id)), today)} all={data.passes} /> })),
    ...data.loans.filter(l => l.loan.status === "active" || l.loan.status === "pending_review").map(l => ({ k: l.loan.loan_id, el: <LoanCard key={l.loan.loan_id} v={l} /> }))];
  // 환불까지 끝났거나, 다 썼거나, 기한이 지난 이용권은 '완료'로 세요.
  const finished = (p: Pass) => refunded(p) || (p.usage.used_sessions != null && p.contract.total_sessions != null && p.usage.used_sessions >= p.contract.total_sessions) || (!!p.contract.expires_on && p.contract.expires_on < today);
  const use = data.passes.filter(p => !watching(p) && !finished(p));
  const donePasses = data.passes.filter(p => !watching(p) && finished(p));
  const doneLoans = data.loans.filter(l => l.loan.status === "completed");
  const done = [...donePasses.map(p => ({ k: p.pass_id, el: <PassCard key={p.pass_id} p={p} alert={alertOf(p)} all={data.passes} /> })), ...doneLoans.map(l => ({ k: l.loan.loan_id, el: <LoanCard key={l.loan.loan_id} v={l} /> }))];
  const count = need.length + use.length + done.length;
  const none = { all: "", need: "지금 확인할 약속이 없어요.", use: "이용 중인 이용권이 없어요.", done: "아직 끝난 약속이 없어요." }[f];
  if (!count) return <ProductShell current="/passes" title="내 약속" action={plus}>
    <State face="E10" title="아직 챙길 약속이 없어요" action={<Link className="btn pri" href="/register">약속 등록하기</Link>}>이용권이나 빌려준 돈을 하나만 알려 주세요.</State><div className="mt-16"><RowLink href="/transfers" title="이용권 양도·양수" sub="넘기거나 넘겨받기 전에 조건을 확인해요" /></div></ProductShell>;
  return <ProductShell current="/passes" title="내 약속" action={plus}>
    <div className="filters" role="group" aria-label="약속 거르기">
      {([["all", `전체 ${count}`], ["need", `챙기는 중 ${need.length}`], ["use", `이용 중 ${use.length}`], ["done", `완료 ${done.length}`]] as [F, string][])
        .map(([v, l]) => <button key={v} type="button" aria-pressed={f === v} onClick={() => setF(v)}>{l}</button>)}
    </div>
    {(f === "all" || f === "need") && need.length > 0 && <div className="stack mt-8">{need.map(x => x.el)}</div>}
    {(f === "all" || f === "use") && use.length > 0 && <>{f === "all" && need.length > 0 && <SecT title="이용 중" />}<div className="stack">{use.map(p => <PassCard key={p.pass_id} p={p} all={data.passes} />)}</div></>}
    {(f === "all" || f === "done") && done.length > 0 && <>{f === "all" && <SecT title="완료" />}<div className="stack">{done.map(d => d.el)}</div></>}
    {f === "all" && <PassPortfolio passes={data.passes} />}
    {f !== "all" && !{ need, use, done }[f].length && <p className="p dim mt-24">{none}</p>}
    <Link className="btn sec mt-24" href="/register"><TdIcon name="plus" />약속 등록하기</Link>
    <div className="mt-16"><RowLink href="/transfers" title="이용권 양도·양수" sub="넘기거나 넘겨받기 전에 조건을 확인해요" /></div>
    <div className="mt-16"><RowLink href="/refunds" title="환불 달력" sub="돌려받을 돈을 날짜별로 봐요" /></div>
  </ProductShell>;
}
