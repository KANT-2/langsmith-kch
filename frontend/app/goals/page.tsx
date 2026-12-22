"use client";
// 맡긴 일. 진행 중인 일과 끝난 일을 서버 상태 그대로 보여요 (GET /api/goals · /api/loan-goals).
import Link from "next/link";
import { ProductShell } from "@/components/product-shell";
import { Failed, Loading, useServer } from "@/components/td/state";
import { Lead, RowLink, State } from "@/components/td/flow";
import { Chip, SCENE } from "@/components/td/ui";
import { api, request, wave, type Goal } from "@/lib/api";
import { formatDate } from "@/lib/copy";
import { goalStatus } from "@/lib/goal";
import { passTag, placeOf } from "@/lib/today";
import type { Pass } from "@/lib/types";

type LoanGoal = { goal_id: string; loan_id: string; title: string; status: string; next_check_on: string | null };
type Data = { goals: Goal[]; loans: LoanGoal[]; passes: Pass[] };
const over = (s: string) => s === "completed" || s === "cancelled";

export default function Goals() {
  const { data, error, reload } = useServer<Data>(async (signal) => {
    const [goals, loans, passes] = await Promise.all([wave.goals(signal), request<LoanGoal[]>("/api/loan-goals", { signal }), api.passes(signal).catch(() => [] as Pass[])]);
    return { goals, loans, passes };
  });
  const shell = (b: React.ReactNode) => <ProductShell current="/goals" title="맡긴 일">{b}</ProductShell>;
  if (error) return shell(<Failed message={error} onRetry={reload} />);
  if (!data) return shell(<Loading>맡긴 일을 불러오고 있어요.</Loading>);
  const rows = [...data.goals.map((g) => {
    const p = data.passes.find((x) => x.pass_id === g.pass_id), st = goalStatus(g.status);
    return { key: g.goal_id, href: `/goals/${encodeURIComponent(g.goal_id)}`, title: g.title, status: g.status, mine: g.needs_approval, st, done: g.progress.done, total: g.progress.total,
      who: p ? [placeOf(p), passTag(p, data.passes)].filter(Boolean).join(" · ") : "", next: g.next_check_on };
  }), ...data.loans.map((g) => ({ key: g.goal_id, href: `/loans/${encodeURIComponent(g.loan_id)}`, title: g.title, status: g.status, mine: false, st: goalStatus(g.status), done: 0, total: 0, who: "빌려준 돈", next: g.next_check_on }))];
  const on = rows.filter((r) => !over(r.status)).sort((a, b) => Number(b.mine) - Number(a.mine)), off = rows.filter((r) => over(r.status));
  if (!rows.length) return shell(<State face={SCENE.wait} title="지금은 두 손이 비어 있어요" action={<Link className="btn pri" href="/passes">맡길 약속 고르기</Link>}>
    약속을 골라 “끝까지 챙겨 줘”라고 맡기면, 요청서 준비부터 입금 확인까지 이어서 챙길게요.</State>);
  const row = (r: typeof rows[number]) => <Link className="task" href={r.href} key={r.key}>
    <span className="top"><Chip tone={r.st.tone}>{r.mine ? "내가 볼 차례" : r.st.label}</Chip>{r.next && !over(r.status) && <span className="cap num">다음 확인 {formatDate(r.next)}</span>}</span>
    <b>{r.title}</b>{r.who && <span className="sub">{r.who}</span>}
    {r.total > 0 && <span className="steps" aria-label={`${r.total}단계 중 ${r.done}단계 끝남`}>{Array.from({ length: r.total }, (_, i) => <i key={i} className={i < r.done ? "on" : ""} />)}<em className="num">{r.done}/{r.total}</em></span>}
  </Link>;
  return shell(<>
    <Lead title={on.length ? <>챙기고 있는 일이<br />{on.length}개 있어요.</> : "맡긴 일을 모두 끝냈어요."}>{on.some((r) => r.mine) ? "승인하기 전에는 아무것도 저장하거나 보내지 않아요." : "답장과 입금이 확인될 때까지 이어서 볼게요."}</Lead>
    {on.map(row)}
    {off.length > 0 && <><h2 className="lbl-s">끝난 일 {off.length}개</h2>{off.map(row)}</>}
    <div className="mt-24"><RowLink href="/passes" title="다른 약속도 맡기기" sub="약속을 고르면 맡길 수 있어요" /></div>
  </>);
}
