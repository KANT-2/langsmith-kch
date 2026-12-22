"use client";
// H1 홈. 상황에 따라 세 얼굴이에요: 첫 방문 · 별일 없는 날 · 확인할 일이 있는 날 (UX 지시서 4쪽).
// 가장 급한 일 하나만 크게, 나머지는 접어 둬요. 순서는 서버 GET /api/priorities 를 따르고(lib/today.ts), 숫자는 서버 값 그대로예요.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { ProactiveVoiceCard } from "@/components/proactive-voice";
import { FirstMeet, FirstVisit, greeted } from "@/components/first-meet";
import { Sheet } from "@/components/ui";
import { Band, RowLink, State, TodayAction } from "@/components/td/flow";
import { Face } from "@/components/td/ui";
import { api, errorMessage, getCase, request, v15, wave, type Goal, type LoanView, type RefundCheck, type WeeklyBriefing } from "@/lib/api";
import { formatDate } from "@/lib/copy";
import { goalStatus } from "@/lib/goal";
import { activeCasesWithFailures } from "@/lib/inbox";
import { nextCheck, todayItems, type Priority } from "@/lib/today";
import type { Case, Pass } from "@/lib/types";

type Data = { active: Case[]; all: Case[]; passes: Pass[]; loans: LoanView[]; refunds: RefundCheck[]; goals: Goal[]; priorities: Priority[];
  name: string | null; today: string; label: string; week: WeeklyBriefing | null; partial: boolean };

// 한 가지 자료를 못 불러와도 홈 전체가 깨지지 않게, 자료마다 따로 받아요.
// 중단(AbortError)만 그대로 올리고, 나머지 오류는 기본값으로 바꾼 뒤 partial 로 알려요.
function part<T>(job: Promise<T>, fallback: T, onFail: (e: unknown) => void): Promise<T> {
  return job.catch(e => {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    onFail(e); return fallback;
  });
}

export default function Home() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [more, setMore] = useState(false);
  const [week, setWeek] = useState(false);
  const [looking, setLooking] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    const signal = abort.signal;
    const failures: unknown[] = [];
    const fail = (e: unknown) => { failures.push(e); };
    Promise.all([
      part(api.records(signal).then(records => activeCasesWithFailures(records, id => getCase(id, signal), id => api.drafts(id, signal))),
        { cases: [], failed: 0 }, fail),
      part(v15.cases(signal), [] as Case[], fail), part(api.passes(signal), null as Pass[] | null, fail), part(v15.loans(signal), null as LoanView[] | null, fail),
      part(wave.refundChecks(signal).then(r => r.checks), [] as RefundCheck[], fail),
      part(wave.goals(signal), [] as Goal[], fail),
      request<Priority[]>("/api/priorities", { signal }).catch(() => [] as Priority[]),
      v15.profile(signal).catch(() => ({ display_name: null })),
      wave.weekly(signal).catch(() => null),
    ]).then(([active, all, passes, loans, refunds, goals, priorities, profile, week]) => {
      if (signal.aborted) return;
      // 이용권과 빌려준 돈을 둘 다 못 불러왔으면 보여 줄 게 없어서 전체 오류로 알려요.
      if (passes === null && loans === null) { setError(errorMessage(failures[0])); return; }
      const now = new Date();
      setData({ active: active.cases, all, passes: passes ?? [], loans: loans ?? [], refunds, goals, priorities, name: profile.display_name, week,
        partial: failures.length > 0 || active.failed > 0,
        today: now.toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" }),
        label: now.toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "long" }) });
      setLooking(greeted());
    }).catch(e => { if (!signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, []);

  if (error) return <ProductShell current="/"><State face="E14" title="약속을 불러오지 못했어요" alert
    action={<button type="button" className="btn pri" onClick={() => window.location.reload()}>다시 불러오기</button>}>{error}</State></ProductShell>;
  if (!data) return <ProductShell current="/"><p className="sub mt-8" role="status">약속을 살펴보고 있어요.</p></ProductShell>;

  const empty = !data.passes.length && !data.loans.length;
  if (empty && !looking && !data.partial) return <ProductShell current="/"><FirstVisit name={data.name} onLook={() => setLooking(true)} /></ProductShell>;

  const latest = data.all.filter(c => !data.all.some(o => o.supersedes_case_id === c.case_id));
  const silent = latest.filter(c => c.decision === "SILENT").length;
  const loans = data.loans.filter(l => l.loan.status !== "completed" && l.loan.status !== "cancelled");
  const items = todayItems(data), [first, ...rest] = items;
  const goals = data.goals.filter(g => g.status !== "completed" && g.status !== "cancelled");
  const next = nextCheck({ loans, refunds: data.refunds, week: data.week?.deadlines ?? [], today: data.today, passes: data.passes });
  const promises = data.passes.length + loans.length;
  const days = data.week?.deadlines ?? [];

  return <ProductShell current="/">
    <p className="sub mt-8">{data.label}</p>
    {data.partial && <div className="td-note mt-12" role="status">
      <span>일부 소식을 불러오지 못했어요. 보이는 내용은 그대로 확인할 수 있어요.</span>
      <button type="button" className="btn xs ghost" onClick={() => window.location.reload()}>다시 불러오기</button></div>}

    {first ? <>
      <h2 className="h-xl">{data.name && items.length === 1 ? <>{data.name}님,<br />오늘은 이것만.</> : <>오늘 확인할 일 <span className="hl-coral">{items.length}개</span></>}</h2>
      <TodayAction tone={first.tone} chip={first.chip} title={first.title} reason={first.reason} face={first.face}>
        <Link className="btn pri" href={first.href}>{first.action}</Link>
      </TodayAction>
      {rest.length > 0 && <section className="mt-24" aria-label="다른 할 일">
        <div className="band-h"><span>다른 할 일 {rest.length}개</span><button type="button" className="link" aria-expanded={more} onClick={() => setMore(!more)}>{more ? "접기" : "펼치기"}</button></div>
        {more && rest.map(x => <RowLink key={x.key} href={x.href} chip={x.chip} tone={x.tone} title={x.title} end={x.meta} />)}

      </section>}
    </> : <>
      <h2 className="h-xl">{data.partial ? "일부 약속을 확인하지 못했어요." : empty ? "아직 챙길 약속이 없어요." : "오늘은 마음 놓으세요."}</h2>
      <p className="p dim">{data.partial ? "빠진 일정이 있을 수 있어요. 다시 불러와 주세요." : empty ? "이용권이나 빌려준 돈을 하나만 알려 주세요. 기한과 소식은 제가 지켜볼게요." : "떼돈이 챙기고 있어요. 새 소식이 오면 먼저 살펴볼게요."}</p>
      <div style={{ width: 148, margin: "28px auto 8px" }}><Face k={data.partial ? "E14" : empty ? "E10" : "E11"} /></div>
    </>}

    {promises > 0 && <Band title="챙기는 중" more="전체 보기" href="/passes">
      <RowLink href="/passes" title="내 약속" end={`${promises}건`} />
      {goals.length > 0 && <RowLink href={goals.length === 1 ? `/goals/${encodeURIComponent(goals[0].goal_id)}` : "/agent#goals"} title="떼돈이 맡은 일" end={`${goals.length}건${goals.length === 1 ? ` · ${goalStatus(goals[0].status).label}` : ""}`} />}
      {next && <RowLink onClick={() => setWeek(true)} title="다음 확인" sub={next.what} end={formatDate(next.date)} />}
      {silent > 0 && <RowLink href="/records?f=SILENT" title="조용히 지나간 소식" sub="왜 알리지 않았는지 볼 수 있어요" end={`${silent}건`} />}
    </Band>}

    {empty ? <Link className="btn pri" href="/register">약속 등록하기</Link>
      : !first && <button type="button" className="btn sec" onClick={() => setWeek(true)}>이번 주 일정 보기</button>}
    <ProactiveVoiceCard />
    <div className="mt-16">
      {!empty && <RowLink href="/register" title="약속 등록하기" sub="이용권 · 빌려준 돈" />}
      <RowLink href="/notices/new" title="받은 소식 넣기" sub="가게 문자나 공지를 넣으면 내 약속과 대조해요" />
    </div>

    <FirstMeet name={data.name} onNamed={(name) => setData({ ...data, name })} />
    <div className="sj"><Sheet open={week} title="이번 주 일정" onClose={() => setWeek(false)}
      footer={<Link className="sj-btn sj-btn--outline sj-btn--block" href="/refunds">환불 달력 보기</Link>}>
      <div className="td">
        {data.week && <p className="sub">{formatDate(data.week.week_start)} ~ {formatDate(data.week.week_end)}</p>}
        {days.length ? days.map((d, i) => <div className="kv" key={i}><span className="k" style={{ flex: 1 }}>{d.title}{deadlineOwner(data, d)}</span><span className="v num">{formatDate(d.date)}</span></div>)
          : <p className="p mt-12">이번 주에는 정해진 날짜가 없어요.</p>}
        {next && !days.some(d => d.date.slice(0, 10) === next.date) && <div className="kv"><span className="k" style={{ flex: 1 }}>그다음 · {next.what}</span><span className="v num">{formatDate(next.date)}</span></div>}
        {!!data.week?.counts.refunds_in_progress && <div className="kv"><span className="k">환불 기다리는 중</span><span className="v num">{data.week.counts.refunds_in_progress}건</span></div>}
        {!!data.week?.counts.refunds_partial && <div className="kv"><span className="k">일부만 받은 환불</span><span className="v num">{data.week.counts.refunds_partial}건</span></div>}
      </div>
    </Sheet></div>
  </ProductShell>;
}

// 같은 가게의 기한이 여러 이용권에 있으면(예: 데모의 사용자 A·D) 누구 이용권인지 붙여 중복처럼 보이지 않게 해요.
function deadlineOwner(data: Data, d: WeeklyBriefing["deadlines"][number]): string {
  const same = data.week?.deadlines.filter(x => x.title === d.title && x.date === d.date).length ?? 0;
  if (same < 2 || !d.pass_id) return "";
  const owner = data.passes.find(p => p.pass_id === d.pass_id)?.member?.display_name;
  return owner ? ` (${owner})` : "";
}
