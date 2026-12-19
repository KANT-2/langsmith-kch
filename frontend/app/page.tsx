"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Banner, Button, DecisionChip, SectionHeader } from "@/components/ui";
import { ProductShell } from "@/components/product-shell";
import { api, getCase, errorMessage } from "@/lib/api";
import { activeCases } from "@/lib/inbox";
import type { Case } from "@/lib/types";

export default function Home() {
  const [cases, setCases] = useState<Case[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    const signal = abort.signal;
    api.records(signal).then(records => activeCases(records, id => getCase(id, signal), id => api.drafts(id, signal)))
      .then(items => { if (!signal.aborted) setCases(items); })
      .catch(e => { if (!signal.aborted) setError(errorMessage(e)); })
      .finally(() => { if (!signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, []);

  return <ProductShell current="/">
    <section className="promise-hero">
      <div>
        <span className="promise-kicker">오늘의 약속</span>
        <h1 className="sj-display" aria-live="polite">{loading ? "약속을 살펴보고 있어요" : error ? "확인할 일을 불러오지 못했어요" :
          cases.length ? `지금 확인할 약속이 ${cases.length}건 있어요` : "지금은 확인할 일이 없어요"}</h1>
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
    <SectionHeader title="확인할 일" action={<Link href="/records" className="sj-btn sj-btn--text">처리 기록 보기</Link>} />
    {loading ? <p role="status">최근 기록을 불러오고 있어요.</p> : error ?
      <Banner title={error}><Button variant="text" onClick={() => window.location.reload()}>다시 불러오기</Button></Banner> :
      cases.length ? cases.map(c => <Link className="promise-row" key={c.case_id} href={`/cases/${encodeURIComponent(c.case_id)}`}>
        <DecisionChip decision={c.decision} /><strong>{c.summary}</strong><span aria-hidden="true">→</span>
      </Link>) : <p className="promise-empty">새 소식이 오면 먼저 알려 드릴게요. 확인이 끝난 약속은 처리 기록에 남아요.</p>}
  </ProductShell>;
}
