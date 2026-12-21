"use client";
// H1 홈 · 오늘의 브리핑 (v1.5). 확인할 일·보류·조용히 지나간 일 숫자는 /api/cases, 알림은 /api/notifications,
// 약속은 /api/passes · /api/loans, 이번 주 기한·환불은 /api/briefings/weekly 에서 그대로 가져와요.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { ActiveGoals } from "@/components/active-goals";
import { Priorities } from "@/components/priorities";
import { ProactiveVoiceCard } from "@/components/proactive-voice";
import { FirstMeet } from "@/components/first-meet";
import { TdIcon } from "@/components/td/icon";
import { LoanCard, PassCard, dLabel, daysUntil } from "@/components/td/promise-card";
import { Chip, Face, Peek, SecT } from "@/components/td/ui";
import { api, errorMessage, getCase, v15, wave, type LoanView, type WeeklyBriefing } from "@/lib/api";
import { BRAND_TO } from "@/lib/brand";
import { activeCasesWithFailures } from "@/lib/inbox";
import type { Case, Pass } from "@/lib/types";

type Data = { active: Case[]; all: Case[]; passes: Pass[]; loans: LoanView[]; name: string | null; today: string; week: WeeklyBriefing | null; partial: boolean };

// 한 가지 자료를 못 불러와도 홈 전체가 깨지지 않게, 자료마다 따로 받아요.
// 중단(AbortError)만 그대로 올리고, 나머지 오류는 기본값으로 바꾼 뒤 partial 로 알려요.
function part<T>(job: Promise<T>, fallback: T, onFail: (e: unknown) => void): Promise<T> {
  return job.catch(e => {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    onFail(e); return fallback;
  });
}

// 오늘의 브리핑 한 줄. 알릴 일이 0개일 때 "0개만 골랐고"처럼 어색하게 나오지 않게 경우를 나눠요.
function briefLine(action: number, silent: number) {
  if (!action && !silent) return <>지금은 알릴 일이 없어요.<br />새 소식이 오면 먼저 살펴볼게요.</>;
  if (!action) return <>지금은 알릴 일이 없어요.<br />{silent}개는 조용히 지켜보고 있어요.</>;
  if (!silent) return <>꼭 알려 드릴 일 {action}개를<br />골라 두었어요.</>;
  return <>알릴 일 {action}개만 골랐고,<br />{silent}개는 조용히 지켜봤어요.</>;
}

export default function Home() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    const signal = abort.signal;
    const failures: unknown[] = [];
    const fail = (e: unknown) => { failures.push(e); };
    Promise.all([
      part(api.records(signal).then(records => activeCasesWithFailures(records, id => getCase(id, signal), id => api.drafts(id, signal))),
        { cases: [], failed: 0 }, fail),
      part(v15.cases(signal), [] as Case[], fail), part(api.passes(signal), null as Pass[] | null, fail), part(v15.loans(signal), null as LoanView[] | null, fail),
      v15.profile(signal).catch(() => ({ display_name: null })),
      wave.weekly(signal).catch(() => null),
    ]).then(([active, all, passes, loans, profile, week]) => {
      if (signal.aborted) return;
      // 이용권과 빌려준 돈을 둘 다 못 불러왔으면 보여 줄 게 없어서 전체 오류로 알려요.
      if (passes === null && loans === null) { setError(errorMessage(failures[0])); return; }
      setData({ active: active.cases, all, passes: passes ?? [], loans: loans ?? [], name: profile.display_name, week,
        partial: failures.length > 0 || active.failed > 0,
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
      {data.partial && <div className="td-note mt-12" role="status">
        <span>일부 소식을 불러오지 못했어요. 보이는 내용은 그대로 확인할 수 있어요.</span>
        <button type="button" className="btn xs ghost" onClick={() => window.location.reload()}>다시 불러오기</button></div>}
      <Link className="askbar mt-16" href="/agent"><span className="av"><Face k="E06" /></span><span className="q"><b>{BRAND_TO} 물어보기</b><small>“친구 B 언제 갚기로 했지?”</small></span><span className="go"><TdIcon name="mic" /></span></Link>
      <FirstMeet name={data.name} onNamed={(name) => setData({ ...data, name })} />
      <ProactiveVoiceCard />
      <div className="brief mt-28">
        <span className="bm bob" aria-hidden="true"><Face k={todo ? "E07" : "E11"} /></span>
        <div className="bh"><span className="dotl" />오늘의 브리핑</div>
        <h2>{briefLine(n.action, n.silent)}</h2>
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
        {data.week.deadlines.slice(0, 3).map((d, i) => <p key={i} className="sub mt-8"><b>{d.date.slice(5).replace("-", ".")}</b> · {d.title}{deadlineOwner(data, d)}</p>)}
        {data.week.counts.refunds_in_progress > 0 && <p className="sub mt-8">환불 기다리는 중 {data.week.counts.refunds_in_progress}건</p>}
      </div>}

      <Priorities />
      <ActiveGoals />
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

// 같은 가게의 기한이 여러 이용권에 있으면(예: 데모의 사용자 A·D) 누구 이용권인지 붙여 중복처럼 보이지 않게 해요.
function deadlineOwner(data: Data, d: WeeklyBriefing["deadlines"][number]): string {
  const same = data.week?.deadlines.filter(x => x.title === d.title && x.date === d.date).length ?? 0;
  if (same < 2 || !d.pass_id) return "";
  const owner = data.passes.find(p => p.pass_id === d.pass_id)?.member?.display_name;
  return owner ? ` (${owner})` : "";
}
