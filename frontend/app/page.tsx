"use client";
// H1 홈 · 오늘의 브리핑 (v1.5). 확인할 일·보류·조용히 지나간 일 숫자는 /api/cases, 알림은 /api/notifications,
// 약속은 /api/passes · /api/loans, 이번 주 기한·환불은 /api/briefings/weekly 에서 그대로 가져와요.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { LoanCard, PassCard, dLabel, daysUntil } from "@/components/td/promise-card";
import { Chip, Face, Peek, SecT } from "@/components/td/ui";
import { api, errorMessage, getCase, v15, wave, type LoanView, type WeeklyBriefing } from "@/lib/api";
import { BRAND_TO } from "@/lib/brand";
import { activeCases } from "@/lib/inbox";
import type { Case, Pass } from "@/lib/types";

type Data = { active: Case[]; all: Case[]; passes: Pass[]; loans: LoanView[]; name: string | null; today: string; week: WeeklyBriefing | null };

export default function Home() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    const signal = abort.signal;
    Promise.all([
      api.records(signal).then(records => activeCases(records, id => getCase(id, signal), id => api.drafts(id, signal))),
      v15.cases(signal), api.passes(signal), v15.loans(signal),
      v15.profile(signal).catch(() => ({ display_name: null })),
      wave.weekly(signal).catch(() => null),
    ]).then(([active, all, passes, loans, profile, week]) => {
      if (!signal.aborted) setData({ active, all, passes, loans, name: profile.display_name, week,
        today: new Date().toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "long" }) });
    }).catch(e => { if (!signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, []);

  if (error) return <ProductShell current="/"><div className="td-err" role="alert">{error}</div>
    <button type="button" className="btn ghost mt-16" onClick={() => window.location.reload()}>다시 불러오기</button></ProductShell>;
  if (!data) return <ProductShell current="/"><p className="sub mt-8" role="status">약속을 살펴보고 있어요.</p></ProductShell>;

  const latest = data.all.filter(c => !data.all.some(o => o.supersedes_case_id === c.case_id));
  const n = { action: data.active.filter(c => c.decision === "ACTION").length, hold: latest.filter(c => c.decision === "HOLD").length, silent: latest.filter(c => c.decision === "SILENT").length };
  const loans = data.loans.filter(l => l.loan.status !== "completed" && l.loan.status !== "cancelled");
  const soon = loans.map(l => ({ l, d: daysUntil(l.loan.due_on) })).filter(x => x.d != null && x.d <= 7 && x.d >= 0);
  const todo = data.active.length + soon.length;
  const closurePass = new Set(data.all.filter(c => c.classification?.notice_type === "closure").map(c => c.pass_id));
  const holdPass = new Set(latest.filter(c => c.decision === "HOLD").map(c => c.pass_id));
  const who = data.name ? `${data.name}님` : "오늘";

  if (!data.passes.length && !data.loans.length) return <ProductShell current="/">
    <div className="mt-8" style={{ display: "grid", placeItems: "center" }}><div style={{ width: 200 }}><Face k="E10" /></div></div>
    <h2 className="h-xl mt-24">아직 챙길 약속이 없어요</h2>
    <p className="p">결제한 이용권이나 빌려준 돈을 하나만 알려 주세요. 기한과 소식은 제가 지켜볼게요.</p>
    <Link className="btn pri mt-20" href="/register">약속 등록하기</Link>
  </ProductShell>;

  return <ProductShell current="/">
    <div className="stagger">
      <div className="mt-8"><p className="sub">{data.today}</p>
        <h2 className="h-xl" style={{ marginTop: 2 }}>{todo ? <>{who}, 확인할 일이<br /><span className="hl-forest">{todo}개</span> 있어요</> : <>{who}은 알릴 일이 없어요</>}</h2></div>
      <Link className="askbar mt-16" href="/agent"><span className="av"><Face k="E06" /></span><span className="q"><b>{BRAND_TO} 물어보기</b><small>“친구 B 언제 갚기로 했지?”</small></span><span className="go"><TdIcon name="mic" /></span></Link>
      <div className="brief mt-28">
        <span className="bm bob" aria-hidden="true"><Face k={todo ? "E07" : "E11"} /></span>
        <div className="bh"><span className="dotl" />오늘의 브리핑</div>
        <h2>알릴 일 {n.action}개만 골랐고,<br />{n.silent}개는 조용히 지켜봤어요.</h2>
        <div className="cnt">
          <Link href="/notifications"><b className="num">{n.action}</b><span>확인 필요</span></Link>
          <Link href="/records?f=HOLD"><b className="num">{n.hold}</b><span>보류 중</span></Link>
          <Link href="/records?f=SILENT"><b className="num">{n.silent}</b><span>조용히 지나감</span></Link>
        </div>
        <Link className="why" href="/records"><TdIcon name="help" />왜 이것만 골랐는지 보기</Link>
      </div>

      {data.week && (data.week.deadlines.length > 0 || data.week.counts.refunds_in_progress > 0) && <div className="card tight mt-16">
        <div className="row" style={{ gap: 6 }}><Chip tone="line">이번 주 {data.week.week_start.slice(5).replace("-", ".")}~{data.week.week_end.slice(5).replace("-", ".")}</Chip>
          {data.week.counts.refunds_partial > 0 && <Chip tone="amber">일부만 받은 환불 {data.week.counts.refunds_partial}건</Chip>}</div>
        {data.week.deadlines.slice(0, 3).map((d, i) => <p key={i} className="sub mt-8"><b>{d.date.slice(5).replace("-", ".")}</b> · {d.title}</p>)}
        {data.week.counts.refunds_in_progress > 0 && <p className="sub mt-8">환불 기다리는 중 {data.week.counts.refunds_in_progress}건</p>}
      </div>}

      <SecT title="지금 확인할 일" />
      <div className="stack">
        {data.active.map(c => <Link key={c.case_id} className={`card press ${c.decision === "HOLD" ? "amber" : ""}`} href={`/cases/${encodeURIComponent(c.case_id)}`}>
          <div className="row" style={{ gap: 8 }}>{c.decision === "HOLD" ? <Chip tone="amber">확인 필요</Chip> : c.classification?.notice_type === "closure" ? <Chip tone="coral">운영 종료</Chip> : <Chip tone="forest">요청서 준비됨</Chip>}<Chip tone="line">{new Date(c.created_at).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric" })} 확인</Chip></div>
          <h3 className="h-md mt-12">{c.summary}</h3>
          <span className="btn xs sec mt-12" style={{ display: "inline-flex" }}>{c.decision === "HOLD" ? "확인할 자료 보기" : "요청서 검토하기"}<TdIcon name="right" /></span>
        </Link>)}
        {soon.map(({ l, d }) => <Link key={l.loan.loan_id} className="card press with-peek" href={`/loans/${encodeURIComponent(l.loan.loan_id)}`}>
          <Peek k="E04" pos="r-mid" />
          <div className="row" style={{ gap: 8 }}><Chip tone="coral">{dLabel(d)}</Chip><Chip tone="line">빌려준 돈</Chip></div>
          <h3 className="h-md mt-12">{l.loan.counterparty_ref} 상환일이<br />{l.loan.due_on?.replaceAll("-", ".")}이에요</h3>
          <p className="sub">남은 금액 {l.balance?.toLocaleString("ko-KR") ?? "미확인"}원</p>
        </Link>)}
        {!todo && <p className="td-empty">새 소식이 오면 먼저 알려 드릴게요. 확인이 끝난 약속은 처리 기록에 남아요.</p>}
      </div>
      <Link className="btn ghost mt-16" href="/notices"><TdIcon name="paste" />받은 소식 확인하기</Link>

      <SecT title="내 약속" more="전체" href="/passes" />
      <div className="hs">
        {data.passes.map(p => <PassCard key={p.pass_id} p={p} alert={closurePass.has(p.pass_id) ? "closure" : holdPass.has(p.pass_id) ? "hold" : undefined} />)}
        {loans.map(l => <LoanCard key={l.loan.loan_id} v={l} />)}
      </div>
      <div className="qt mt-16">
        <Link href="/passes"><b className="num">{data.passes.length}</b><span>이용권</span></Link>
        <Link href="/passes"><b className="num">{loans.length}</b><span>빌려준 돈</span></Link>
        <Link href="/passes"><b className="num">{data.loans.length - loans.length}</b><span>완료</span></Link>
      </div>
      <Link className="agent-strip mt-16" href="/memory"><TdIcon name="spark" /><span><b>기억하는 것 보기</b>거절한 추천은 7일 동안 다시 권하지 않아요</span><TdIcon name="right" /></Link>
    </div>
  </ProductShell>;
}
