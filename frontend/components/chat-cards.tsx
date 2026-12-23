"use client";
// 대화 속 결과물. 서버가 답과 함께 준 자료(data)와 실제로 부른 도구(tool_calls)만 카드로 옮겨요. 화면이 금액이나 진행을 만들지 않아요.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { TdIcon } from "@/components/td/icon";
import { api, getCase, type AgentReply } from "@/lib/api";
import { MAX_CARDS, asksInstallment, cardsOf, noticeHref, readTrail, type AmountRow, type CaseRow } from "@/lib/chat-cards";
import { formatDate } from "@/lib/copy";
import { goalStatus } from "@/lib/goal";
import type { Draft, Pass } from "@/lib/types";

const won = (n: number) => `${n.toLocaleString("ko-KR")}원`;

export function ChatCards({ reply }: { reply: AgentReply }) {
  const c = cardsOf(reply), trail = readTrail(reply), notice = noticeHref(reply);
  return <>
    {asksInstallment(reply) ? c.amounts.some((a) => a.remaining_installment_principal) && <div className="cc list">{c.amounts.filter((a) => a.remaining_installment_principal).map((a) => <Link key={a.pass_id} href={`/passes/${encodeURIComponent(a.pass_id)}`}>
      <span className="t"><b>{a.label}</b><span>{a.next_billing_on ? `다음 결제 ${formatDate(a.next_billing_on)}` : "다음 결제일을 몰라요"}</span></span>
      <span className="n num">{won(a.remaining_installment_principal!)}</span></Link>)}</div>
      : c.amounts.map((a) => <Amounts key={a.pass_id} a={a} />)}
    {c.cases.map((x) => <CaseCard key={x.case_id} c={x} />)}
    {c.passes.length > 0 && <div className="cc list">{c.passes.slice(0, MAX_CARDS).map((p) => <Link key={p.pass_id} href={`/passes/${encodeURIComponent(p.pass_id)}`}>
      <span className="t"><b>{[p.business_name, p.branch].filter(Boolean).join(" ")}</b><span>{p.product_name}{p.expires_on ? ` · ${formatDate(p.expires_on)}까지` : ""}</span>
        {!!p.total_sessions && p.remaining_sessions != null && <i className="mini" aria-hidden="true"><em style={{ width: `${(p.remaining_sessions / p.total_sessions) * 100}%` }} /></i>}</span>
      {p.remaining_sessions != null && <span className="n num">{p.remaining_sessions}<small>회 남음</small></span>}</Link>)}
      {c.passes.length > MAX_CARDS && <Link className="all" href="/passes">나머지 {c.passes.length - MAX_CARDS}개도 보기</Link>}</div>}
    {c.loans.length > 0 && <div className="cc list">{c.loans.slice(0, MAX_CARDS).map((l) => <Link key={l.loan_id} href={`/loans/${encodeURIComponent(l.loan_id)}`}>
      <span className="t"><b>{l.counterparty_ref}{l.role === "borrower" ? "에게 갚을 돈" : "에게 받을 돈"}</b><span>{l.due_on ? `${formatDate(l.due_on)} 약속` : "날짜를 아직 몰라요"}</span></span>
      <span className="n num">{l.balance == null ? <small>금액 확인 필요</small> : won(l.balance)}</span></Link>)}</div>}
    {c.goals.length > 0 && <div className="cc list">{c.goals.slice(0, MAX_CARDS).map((g) => <Link key={g.goal_id} href={g.source === "case_goal" ? `/goals/${encodeURIComponent(g.goal_id)}` : "/goals"}>
      <span className="t"><b>{g.title}</b><span>{g.needs_approval ? "승인을 기다려요" : goalStatus(g.status).label}{g.progress_total ? ` · ${g.progress_total}단계 중 ${g.progress_done}단계 끝` : ""}</span></span></Link>)}</div>}
    {c.notifications.length > 0 && <div className="cc list">{c.notifications.slice(0, MAX_CARDS).map((n) => <Link key={n.notification_id} href="/notifications"><span className="t"><b>{n.title}</b><span>{n.body}</span></span></Link>)}</div>}
    {notice && <div className="cc list"><Link href={notice}><span className="t"><b>받은 소식 넣기</b><span>센터가 보낸 문자나 공지를 붙여 넣어요</span></span></Link></div>}
    {trail && <p className="trail"><TdIcon name="check" />{trail}</p>}
  </>;
}

/** 성격이 다른 두 금액. 더하지 않고, 계약서 조항을 바로 펼쳐 볼 수 있어요. */
function Amounts({ a }: { a: AmountRow }) {
  const [clauses, setClauses] = useState<NonNullable<Pass["contract"]["clauses"]> | null>(null);
  const [open, setOpen] = useState(false), [bad, setBad] = useState(false);
  function toggle() {
    setOpen(!open);
    if (!clauses) api.passes().then((all) => { setBad(false); setClauses(all.find((p) => p.pass_id === a.pass_id)?.contract.clauses?.filter((c) => /환불|환급|해지/.test(c.title + c.text)) ?? []); }).catch(() => setBad(true));
  }
  if (a.settled) return null;
  return <div className="cc sum"><b className="h">{a.label}</b>
    {!!a.refund_received && !!a.refund_remaining && <><div><span>받은 돈</span><strong className="num">{won(a.refund_received)}</strong></div>
      <div><span>더 기다리는 돈</span><strong className="num">{won(a.refund_remaining)}</strong></div></>}
    {a.unused_value != null && <div><span>안 쓴 수업 가치</span><strong className="num">{won(a.unused_value)}</strong></div>}
    {!!a.remaining_installment_principal && <div><span>앞으로 낼 할부{a.next_billing_on ? <small>다음 {formatDate(a.next_billing_on)}</small> : null}</span><strong className="num">{won(a.remaining_installment_principal)}</strong></div>}
    <p>{a.remaining_installment_principal ? "서로 다른 돈이라 더하지 않아요. " : ""}남은 횟수로 나눈 값이에요. 돌려받을 돈은 센터 답을 받아야 정해져요.</p>
    <div className="acts"><button type="button" aria-expanded={open} onClick={toggle}>{open ? "계약서 접기" : "계약서에서 보기"}</button><Link href={`/passes/${encodeURIComponent(a.pass_id)}`}>이용권 보기</Link></div>
    {open && (bad ? <p role="alert">계약서를 불러오지 못했어요. 다시 눌러 주세요.</p> : !clauses ? <p role="status">계약서를 찾고 있어요.</p> : clauses.length ? clauses.map((c) => <blockquote key={c.clause_id}><b>계약서 · {c.title}</b>{c.text}</blockquote>) : <p>환불을 적어 둔 조항을 찾지 못했어요.</p>)}
  </div>;
}

/** 사건: 준비한 요청서 초안이나, 더 필요한 자료를 보여 줘요. */
function CaseCard({ c }: { c: CaseRow }) {
  const [drafts, setDrafts] = useState<Draft[]>([]), [need, setNeed] = useState<string[]>([]);
  useEffect(() => {
    const ac = new AbortController();
    if (c.decision === "ACTION") api.drafts(c.case_id, ac.signal).then(setDrafts).catch(() => {});
    if (c.decision === "HOLD") getCase(c.case_id, ac.signal).then((x) => setNeed(x?.checklist ?? [])).catch(() => {});
    return () => ac.abort();
  }, [c.case_id, c.decision]);
  // 초안이 늦게 와서 카드가 길어지면, 보고 있던 카드만 입력창 위로 올려요.
  const box = useRef<HTMLDivElement>(null), size = drafts.length + need.length;
  useEffect(() => {
    const r = size ? box.current?.getBoundingClientRect() : null;
    if (r && r.top > 0 && r.top < window.innerHeight - 200) box.current?.scrollIntoView({ block: "nearest" });
  }, [size]);
  const href = `/cases/${encodeURIComponent(c.case_id)}`;
  return <div className="cc" ref={box} style={{ scrollMarginBottom: "var(--input-space, 240px)", scrollMarginTop: 60 }}><b className="h">{c.summary}</b>
    {drafts.slice(0, 2).map((d) => <div className="draft" key={d.draft_id}><b>{d.title}</b><p>{d.body}</p></div>)}
    {need.length > 0 && <ul>{need.map((x) => <li key={x}>{x}</li>)}</ul>}
    <div className="acts"><Link href={drafts.length ? `${href}?view=drafts` : href}>{drafts.length ? "요청서 보고 정하기" : c.decision === "HOLD" ? "자료 더하기" : "자세히 보기"}</Link></div></div>;
}
