"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Banner, Button, Chip, DecisionChip, SectionHeader } from "@/components/ui";
import { ProductShell } from "@/components/product-shell";
import { api, getCase, errorMessage, refundApi } from "@/lib/api";
import { amountLabel, dueLabel, PHASE_CHIP, refundPhase, todayRefund, todayRefundCopy, toRefund, type Refund } from "@/lib/refunds";
import { activeCases } from "@/lib/inbox";
import type { Case } from "@/lib/types";

export default function Home() {
  const [cases, setCases] = useState<Case[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refund, setRefund] = useState<Refund | null>(null);
  useEffect(() => {
    // 환불 카드는 확인할 일 목록과 따로 불러와, 한쪽이 실패해도 다른 쪽은 보입니다.
    const abort = new AbortController();
    (async () => {
      const views = await refundApi.list(abort.signal);
      const pick = todayRefund(views.map(v => toRefund(v)));
      if (!pick) return;
      // 업체 이름은 서버가 주지 않아 이용권 자료에서 찾습니다.
      const view = views.find(v => v.refund.refund_id === pick.refund_id)!;
      const context = await refundApi.context(view, abort.signal);
      if (!abort.signal.aborted) setRefund(toRefund(view, context));
    })().catch(() => {});
    return () => abort.abort();
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    const signal = abort.signal;
    api.records(signal).then(records => activeCases(records, id => getCase(id, signal), id => api.drafts(id, signal)))
      .then(items => { if (!signal.aborted) setCases(items); })
      .catch(e => { if (!signal.aborted) setError(errorMessage(e)); })
      .finally(() => { if (!signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, []);

  // 손이 필요한 환불(수령 확인·후보·일부 수령)도 오늘 확인할 약속으로 셉니다. 예정만 있는 환불은 세지 않아요.
  const refundTodo = refund && ["awaiting", "candidate", "partial"].includes(refundPhase(refund)) ? 1 : 0;
  return <ProductShell current="/">
    <section className="promise-hero">
      <div>
        <span className="promise-kicker">오늘의 약속</span>
        <h1 className="sj-display" aria-live="polite">{loading ? "약속을 살펴보고 있어요" : error ? "확인할 일을 불러오지 못했어요" :
          cases.length + refundTodo ? `지금 확인할 약속이 ${cases.length + refundTodo}건 있어요` : "지금은 확인할 일이 없어요"}</h1>
        <p>센터에서 받은 소식을 알려 주세요. 남은 수업과 앞으로 낼 금액을 따로 확인해 드려요.</p>
        <Link className="sj-btn" href="/notices">받은 소식 확인하기 <span aria-hidden="true">→</span></Link>
      </div>
      <svg viewBox="0 0 220 170" aria-hidden="true">
        <g transform="rotate(-9 110 90)">
          <rect x="42" y="25" width="135" height="126" rx="15" fill="var(--surface)" stroke="currentColor" strokeWidth="3"/>
          <path d="M43 60h133M74 15v21m69-21v21" stroke="currentColor" strokeWidth="7" strokeLinecap="round"/>
          {[73,109,145].map(x => <g key={x} fill="var(--brand-tint)"><circle cx={x} cy="88" r="10"/><circle cx={x} cy="120" r="10"/></g>)}
        </g>
        <circle cx="161" cy="118" r="39" fill="currentColor"/>
        <path d="m144 119 11 11 23-25" fill="none" stroke="var(--surface)" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round"/>
      </svg>
    </section>
    {refund && <TodayRefund refund={refund} />}
    <SectionHeader title="확인할 일" action={<Link href="/records" className="sj-btn sj-btn--text">처리 기록 보기</Link>} />
    {loading ? <p role="status">최근 기록을 불러오고 있어요.</p> : error ?
      <Banner title={error}><Button variant="text" onClick={() => window.location.reload()}>다시 불러오기</Button></Banner> :
      cases.length ? cases.map(c => <Link className="promise-row" key={c.case_id} href={`/cases/${encodeURIComponent(c.case_id)}`}>
        <DecisionChip decision={c.decision} /><strong>{c.summary}</strong><span aria-hidden="true">→</span>
      </Link>) : <p className="promise-empty">새 소식이 오면 먼저 알려 드릴게요. 확인이 끝난 약속은 처리 기록에 남아요.</p>}
  </ProductShell>;
}

/** H1 '오늘의 한 가지' — 지금 손이 필요한 환불 하나. 날짜는 업체가 안내한 날짜라고 밝힙니다. */
function TodayRefund({ refund }: { refund: Refund }) {
  const phase = refundPhase(refund);
  const chip = PHASE_CHIP[phase];
  const candidate = phase === "candidate";
  return <section aria-labelledby="today-refund">
    <Link className="sj-box refund-today" data-tone={chip.tone === "due" ? "due" : undefined} href={`/refunds/${encodeURIComponent(refund.refund_id)}`}>
      <span className="sj-eyebrow" id="today-refund">오늘의 한 가지</span>
      <span className="refund-today__head"><Chip tone={chip.tone}>{chip.label}</Chip><span className="sj-caption">{refund.business_name} 환불</span></span>
      <strong className="sj-subtitle">{todayRefundCopy(refund)}</strong>
      <span className="sj-caption">{candidate ? "예정일 후보" : "업체가 안내한 날짜"} {dueLabel(candidate ? refund.candidate?.due_on : refund.due_on)} · 금액 {amountLabel(candidate ? refund.candidate?.amount : refund.amount)}</span>
      <span className="refund-today__go">환불 진행 보기 <span aria-hidden="true">→</span></span>
    </Link>
  </section>;
}
