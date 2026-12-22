"use client";
// A3p 이용권 상세 (v1.5). 계약·결제·이용 기록은 /api/passes, 이 이용권의 판단 기록은 /api/cases.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { SourceClaims } from "@/components/source-claims";
import { PassClauses } from "@/components/pass-clauses";
import { OcrRecordPanel } from "@/components/ocr-record";
import { PlaceFinder } from "@/components/place-finder";
import { UsagePace } from "@/components/usage-pace";
import { ContractVersions } from "@/components/contract-versions";
import { ActionDeadlines } from "@/components/action-deadlines";
import { ContractReview } from "@/components/contract-review";
import { RecommendationFeedback } from "@/components/recommendation-feedback";
import { Chip, Dec, Kv, Peek, SecT, man } from "@/components/td/ui";
import { api, errorMessage, v15 } from "@/lib/api";
import type { Case, Pass } from "@/lib/types";

export function PassDetail({ id }: { id: string }) {
  const [data, setData] = useState<{ pass?: Pass; cases: Case[] } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([api.passes(abort.signal), v15.cases(abort.signal)])
      .then(([passes, cases]) => { if (!abort.signal.aborted) setData({ pass: passes.find(p => p.pass_id === id), cases: cases.filter(c => c.pass_id === id) }); })
      .catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, [id]);
  const p = data?.pass;
  const shell = (body: React.ReactNode, cta?: React.ReactNode) => <ProductShell current="/passes" back="/passes" title="이용권 상세" cta={cta}>{body}</ProductShell>;
  if (error) return shell(<div className="td-err" role="alert">{error}</div>);
  if (!data) return shell(<p className="sub" role="status">이용권을 불러오고 있어요.</p>);
  if (!p) return shell(<p className="td-empty">이 이용권을 찾지 못했어요.</p>);
  const total = p.contract.total_sessions, used = p.usage.used_sessions;
  const left = total != null && used != null ? total - used : null;
  const unit = total && p.contract.price ? p.contract.price / total : null;
  const inst = p.payment.installment;
  const closure = data.cases.some(c => c.classification?.notice_type === "closure");
  const last = data.cases.at(-1);
  return shell(<>
    <div className="card dark" style={{ marginTop: 58, overflow: "visible" }}>
      <Peek k="E17" pos="tr" />
      <div className="row" style={{ gap: 6 }}>{closure ? <Chip tone="coral">운영 종료</Chip> : <Chip tone="forest">이용 중</Chip>}<Chip tone="line">이용권</Chip></div>
      <h2 className="h-lg mt-12" style={{ color: "#fff" }}>{p.business.name} {p.business.branch ?? ""}</h2>
      <p className="sub">{total ?? "?"}회 · {man(p.contract.price)}{inst ? ` · ${inst.months}개월 할부` : ""}</p>
      <div className="row between mt-20">
        <div><p className="cap">남은 이용권</p><div className="mid num" style={{ color: "#fff" }}>{left ?? "미확인"}<small style={{ color: "#CFE2BF" }}>회</small></div></div>
        <div style={{ textAlign: "right" }}><p className="cap">미사용 가치 · 단순 환산</p><div className="mid num" style={{ color: "#fff" }}>{left != null && unit != null ? man(Math.round(left * unit)) : "미확인"}</div></div>
      </div>
      {total && used != null ? <div className="bar mt-12" style={{ background: "rgba(255,255,255,.15)" }}><i style={{ width: `${used / total * 100}%`, background: "var(--lime)" }} /></div> : null}
      <p className="cap mt-8">{used ?? "?"}회 사용{p.usage.last_used_on ? ` · 마지막 이용 ${p.usage.last_used_on.replaceAll("-", ".")}` : ""}</p>
    </div>
    <div className="card mt-16">
      <Kv k="결제" v={man(p.payment.amount)} icon="card" small={inst ? `${inst.months}개월 할부 · ${inst.paid_count}회 납부` : "일시 납부"} />
      {inst && <Kv k="남은 할부" v={`${inst.months - inst.paid_count}회`} icon="clock" small={inst.next_billing_on ? `다음 청구 ${inst.next_billing_on.replaceAll("-", ".")}` : undefined} />}
      <Kv k="확정 환불액" v="미확인" icon="help" small="가게 답변 필요" />
      <Kv k="보증보험" v={p.contract.prepayment_guarantee === "not_stated" ? "확인 필요" : p.contract.prepayment_guarantee} icon="shield" />
      <Kv k="계약서 조항" v={`${p.contract.clauses?.length ?? 0}개`} icon="file" />
    </div>
    <Link className="btn ghost sm mt-12" href={`/passes/${encodeURIComponent(p.pass_id)}/edit`}>이용권 정보 고치기</Link>
    <PlaceFinder name={p.business.name} branch={p.business.branch} />
    <SourceClaims passId={p.pass_id} />
    <ActionDeadlines passId={p.pass_id} expiresOn={p.contract.expires_on ?? null} />
    <ContractReview passId={p.pass_id} />
    <RecommendationFeedback passId={p.pass_id} />
    <UsagePace passId={p.pass_id} />
    <PassClauses passId={p.pass_id} />
    <OcrRecordPanel passId={p.pass_id} />
    <ContractVersions passId={p.pass_id} />
    <SecT title="이 약속의 기록" more="전체" href="/records" />
    {data.cases.length ? <ul className="tl">{data.cases.map(c => <li key={c.case_id}><span className={`dot ${c.decision === "HOLD" ? "hold" : "done"}`} /><div>
      <Link href={`/cases/${encodeURIComponent(c.case_id)}`}><b>{c.summary}</b></Link>
      <span>{new Date(c.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })} · <Dec d={c.decision} /></span></div></li>)}</ul>
      : <p className="td-empty">아직 이 이용권으로 확인한 소식이 없어요.</p>}
  </>, last ? <Link className="btn pri" href={`/cases/${encodeURIComponent(last.case_id)}`}>영향 분석 보기</Link> : <Link className="btn pri" href={`/notices/new?pass=${encodeURIComponent(p.pass_id)}`}>받은 소식 전달하기</Link>);
}
