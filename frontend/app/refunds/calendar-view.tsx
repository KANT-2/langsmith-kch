"use client";
// 환불 달력 — 종이 장부 달력을 손안의 장부로. GET /api/passes/refund-checks + GET /api/passes(이름)만 읽어요.
// 상태 바꾸기(받았어요·일부·새 예정일)는 여기서 하지 않고, 날짜를 누르면 H9 환불 확인 화면(/cases/{id}/refund)으로 가요.
import Link from "next/link";
import { useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Failed, Loading, useServer } from "@/components/td/state";
import { Chip, Guard, Hdr, man } from "@/components/td/ui";
import { api, wave } from "@/lib/api";
import { calendarEntries, initialMonth, kstDay, ledgerSummary, monthGrid, shiftMonth, type CalEntry } from "@/lib/refund-calendar";
import type { Pass } from "@/lib/types";
import s from "./calendar.module.css";

const WEEK = ["일", "월", "화", "수", "목", "금", "토"];
const dot = (d: string) => d.replaceAll("-", ".");

export function RefundCalendar() {
  const { data, error, reload } = useServer(async (signal) => {
    const [checks, passes] = await Promise.all([wave.refundChecks(signal), api.passes(signal).catch(() => [] as Pass[])]);
    // 오늘(KST)은 불러올 때 계산해요 — 렌더 중 new Date()는 미리 렌더에 굳어 버려요.
    return { entries: calendarEntries(checks.checks), passes, today: kstDay(new Date().toISOString()) };
  });
  const [ym, setYm] = useState<{ y: number; m: number } | null>(null);
  const [picked, setPicked] = useState<string | null>(null);

  const shell = (body: React.ReactNode) => <ProductShell current="/passes" back="/passes" title="환불 달력">{body}</ProductShell>;
  if (error) return shell(<Failed message={error} onRetry={reload} />);
  if (!data) return shell(<Loading>환불 장부를 불러오고 있어요.</Loading>);

  const { entries, passes, today } = data;
  const nameOf = (id: string) => { const p = passes.find((x) => x.pass_id === id); return p ? `${p.business.name} ${p.business.branch ?? ""}`.trim() : "이용권"; };
  if (!entries.length) return shell(<>
    <Hdr face="E10" eyebrow="환불 달력 · H9" title="아직 장부에 적힌 환불이 없어요" sub="요청서를 보낸 사건에서 가게가 약속한 환불 날짜를 적으면, 이 달력에 올라가요." sm />
    <Link className="btn ghost mt-16" href="/passes"><TdIcon name="promise" />내 약속 보러 가기</Link>
    <Guard>계좌는 보지 않아요. 직접 적은 날짜와 답한 내용만 장부에 올라가요.</Guard>
  </>);

  const cur = ym ?? initialMonth(entries, today);
  const prefix = `${cur.y}-${String(cur.m).padStart(2, "0")}-`;
  const byDay = new Map<string, CalEntry[]>();
  for (const e of entries) byDay.set(e.date, [...(byDay.get(e.date) ?? []), e]);
  const sum = ledgerSummary(entries);
  const attention = entries.filter((e) => e.kind === "asking" || e.kind === "not_received" || e.kind === "partial");
  const shown = picked ? byDay.get(picked) ?? [] : entries.filter((e) => e.date.startsWith(prefix));
  const move = (by: number) => { setYm(shiftMonth(cur, by)); setPicked(null); };

  return shell(<>
    <Hdr face={sum.attention ? "E16" : "E07"} eyebrow="환불 달력 · H9" title="돌려받을 돈 장부" sub="가게가 약속한 날을 장부처럼 적어 두고, 그날이 지나면 제가 먼저 여쭤봐요." sm />

    <div className={`card mt-16 ${s.ledger}`}>
      <div><span className={s.k}>아직 받을 돈</span><b className="num">{sum.due ? man(sum.due) : sum.unknownDue ? "확인 필요" : "0원"}</b>
        <span className={s.sm}>{sum.open}건{sum.unknownDue && sum.due ? " · 금액 모르는 건 제외" : ""}</span></div>
      <div><span className={s.k}>확인 필요</span><b className="num">{sum.attention}건</b><span className={s.sm}>받았는지 답해 주세요</span></div>
      <div><span className={s.k}>받은 돈</span><b className="num">{man(sum.received)}</b><span className={s.sm}>답한 금액 기준</span></div>
    </div>

    {attention.length > 0 && <Guard icon="alert" tone="amber">
      {attention.map((e) => <Link key={e.key} className={s.attn} href={`/cases/${encodeURIComponent(e.case_id)}/refund`}>
        <b>{nameOf(e.pass_id)}</b> · {e.label}{e.due != null ? ` · 남은 ${man(e.due)}` : ""}<TdIcon name="right" />
      </Link>)}
    </Guard>}

    <div className={`card tight mt-16 ${s.cal}`}>
      <div className={s.head}>
        <button type="button" className="ib" aria-label="이전 달" onClick={() => move(-1)}><TdIcon name="back" /></button>
        <h2 aria-live="polite">{cur.y}년 {cur.m}월</h2>
        <button type="button" className="ib" aria-label="다음 달" onClick={() => move(1)}><TdIcon name="right" /></button>
      </div>
      <div className={s.grid} role="group" aria-label={`${cur.y}년 ${cur.m}월 환불 달력`}>
        <div className={s.week} aria-hidden="true">{WEEK.map((w, i) => <span key={w} className={i === 0 ? s.sun : i === 6 ? s.sat : ""}>{w}</span>)}</div>
        {monthGrid(cur.y, cur.m).map((wk, i) => <div key={i} className={s.week}>
          {wk.map((d, j) => {
            if (!d) return <span key={j} className={s.blank} />;
            const list = byDay.get(d) ?? [];
            const open = list.filter((e) => !e.resolved);
            const cls = [s.day, d === today ? s.today : "", picked === d ? s.on : "", list.length && !open.length ? s.done : ""].join(" ");
            const label = `${cur.m}월 ${Number(d.slice(8))}일${list.length ? `, 환불 ${list.length}건` : ""}`;
            return list.length
              ? <button key={d} type="button" className={cls} aria-label={label} aria-pressed={picked === d} onClick={() => setPicked(picked === d ? null : d)}>
                  <span className={s.n}>{Number(d.slice(8))}</span>
                  <span className={s.dots}>{list.slice(0, 3).map((e) => <i key={e.key} className={`${s.dot} ${s[e.tone]} ${e.kind === "prior" ? s.ghost : ""}`} />)}</span>
                  {open[0]?.due != null && <span className={s.amt}>{short(open[0].due)}</span>}
                </button>
              : <span key={d} className={cls} aria-label={label}><span className={s.n}>{Number(d.slice(8))}</span></span>;
          })}
        </div>)}
      </div>
      <div className={s.legend} aria-hidden="true">
        <span><i className={`${s.dot} ${s.ink}`} />예정</span><span><i className={`${s.dot} ${s.amber}`} />확인·일부</span>
        <span><i className={`${s.dot} ${s.coral}`} />못 받음</span><span><i className={`${s.dot} ${s.forest}`} />받음</span>
        <span><i className={`${s.dot} ${s.line} ${s.ghost}`} />바뀐 날</span>
      </div>
    </div>

    <div className="sec-t"><h2>{picked ? `${dot(picked)} 장부` : `${cur.m}월 장부`}</h2>
      {picked && <button type="button" className="more" onClick={() => setPicked(null)}>{cur.m}월 전체</button>}</div>
    {shown.length ? <div className="list">{shown.map((e) => <Row key={e.key} e={e} name={nameOf(e.pass_id)} />)}</div>
      : <p className="td-empty">{picked ? "이 날은 적힌 환불이 없어요." : "이 달에는 적힌 환불이 없어요. 화살표로 다른 달을 볼 수 있어요."}</p>}

    <Guard>계좌는 보지 않아요. 날짜와 금액은 직접 적거나 답한 것만 올라가요. 받았는지 답하기와 예정일 고치기는 환불 확인 화면에서 해요.</Guard>
  </>);
}

function Row({ e, name }: { e: CalEntry; name: string }) {
  const sub = e.kind === "prior" ? `${dot(e.date)} → 새 예정일로 바뀌었어요`
    : e.kind === "later" ? `약속일 ${dot(e.promised_on)} · 이날 다시 여쭤봐요`
    : e.kind === "received" ? `받은 금액 ${man(e.received)}`
    : e.carried ? `${man(e.received)} 받음 · 남은 돈 새 예정일 ${dot(e.date)}`
    : e.kind === "partial" ? `${man(e.received)} 받음 · 새 예정일을 받으면 적어 주세요`
    : `예정일 ${dot(e.date)}`;
  return <Link className={`li ${e.resolved ? s.faded : ""}`} href={`/cases/${encodeURIComponent(e.case_id)}/refund`}>
    <span className={`ico ${e.tone === "coral" ? "coral" : e.tone === "amber" ? "amber" : e.resolved ? "gray" : ""}`}><TdIcon name={e.kind === "received" ? "check" : e.kind === "prior" ? "undo" : "cal"} /></span>
    <span className="tx"><b className={e.kind === "prior" ? s.strike : ""}>{name}</b><span>{sub}</span></span>
    <span className="end"><span className={s.endcol}><Chip tone={e.tone === "ink" ? "" : e.tone} sm>{e.label}</Chip>
      {e.due != null && e.due > 0 && <b className="num">{man(e.due)}</b>}</span><TdIcon name="right" /></span>
  </Link>;
}

/** 칸 안에 들어갈 짧은 금액 (예: 40만, 3.5만) */
function short(n: number): string {
  if (n >= 10000) { const m = n / 10000; return `${Number.isInteger(m) ? m : m.toFixed(1)}만`; }
  return n.toLocaleString("ko-KR");
}
