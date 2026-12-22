// 돈 달력: 환불 · 갚는 날 · 할부 청구 · 이용권 만료를 한 달력에 모아요. 서버가 준 날짜만 쓰고, 모르는 다음 회차는 지어내지 않아요.
import type { LoanView } from "./api.ts";
import type { CalEntry, CalTone } from "./refund-calendar.ts";
import type { Pass } from "./types.ts";

export type MoneyKind = "refund" | "loan" | "bill" | "expire";
export type MoneyEvent = {
  key: string; date: string; kind: MoneyKind; tone: CalTone;
  /** 달력 칸 안의 짧은 이름 (칸이 좁아서 앞 몇 글자만 보여요) */
  short: string;
  title: string; sub: string; amount: number | null; href: string; done: boolean;
};
export const KIND_LABEL: Record<MoneyKind, string> = { refund: "환불", loan: "빌린 돈·빌려준 돈", bill: "할부", expire: "만료" };
/** 한 칸에 이름까지 보여 줄 일정 수. 3개부터는 2개만 보이고 나머지는 '더 보기'로 접어요. */
export const PER_DAY = 2;

export function shortWon(n: number): string {
  if (n >= 10000 && n % 1000 === 0) return `${n / 10000}만`;
  return n.toLocaleString("ko-KR");
}

export function moneyEvents(refunds: CalEntry[], passes: Pass[], loans: LoanView[], name: (passId: string) => string): MoneyEvent[] {
  // 받기 전 금액(due)은 안 쓴 수업 가치를 단순 환산한 값이라, 센터가 답하기 전에는 '환불 192만'처럼 정해진 돈으로 보여 주지 않아요.
  const out: MoneyEvent[] = refunds.map((e) => ({
    key: `refund:${e.key}`, date: e.date, kind: "refund", tone: e.tone, done: e.resolved,
    short: e.kind === "prior" ? "바뀐 날" : e.kind === "received" ? "환불 받음" : "환불 확인일",
    title: `${name(e.pass_id)} 환불`, amount: e.kind === "received" ? e.received : null,
    sub: e.kind === "prior" ? "다른 날로 바뀌었어요" : e.kind === "received" ? e.label : e.kind === "later" ? "이날 다시 여쭤볼게요"
      : e.received ? `${shortWon(e.received)}원 받았어요 · 남은 돈도 센터 답을 받아야 정해져요`
      : `${e.label} · 돌려받을 돈은 센터 답을 받아야 정해져요`,
    href: `/cases/${encodeURIComponent(e.case_id)}/refund`,
  }));
  for (const p of passes) {
    const i = p.payment.installment, href = `/passes/${encodeURIComponent(p.pass_id)}`;
    const stopped = p.resolutions?.some((r) => r.kind === "installment_stopped");
    // 칸에는 'n회차'(이번 청구), 설명에는 '남은 할부 n회'(이번 청구 포함)로 써서, 같은 숫자를 두 뜻으로 쓰지 않아요.
    if (i?.next_billing_on && i.paid_count < i.months && !stopped)
      out.push({ key: `bill:${p.pass_id}`, date: i.next_billing_on, kind: "bill", tone: "coral", done: false, short: `할부 ${i.paid_count + 1}회차`, title: `${name(p.pass_id)} 할부 ${i.paid_count + 1}회차 청구`, sub: `${i.months}개월 할부 · 남은 할부 ${i.months - i.paid_count}회`, amount: null, href });
    if (p.contract.expires_on)
      out.push({ key: `expire:${p.pass_id}`, date: p.contract.expires_on, kind: "expire", tone: "ink", done: false, short: "만료", title: `${name(p.pass_id)} 만료`, sub: "이날까지 쓸 수 있어요", amount: null, href });
  }
  for (const v of loans) {
    const l = v.loan;
    if (!l.due_on || l.status === "cancelled") continue;
    const done = l.status === "completed", mine = l.role === "borrower";
    out.push({ key: `loan:${l.loan_id}`, date: l.due_on, kind: "loan", tone: done ? "forest" : "amber", done, short: `${l.counterparty_ref}${v.balance ? ` ${shortWon(v.balance)}` : ""}`,
      title: mine ? `${l.counterparty_ref}에게 갚을 돈` : `${l.counterparty_ref}에게 받을 돈`, sub: done ? "양쪽이 확인하고 끝난 약속이에요" : mine ? "갚기로 한 날이에요" : "받기로 한 날이에요", amount: done ? 0 : v.balance, href: `/loans/${encodeURIComponent(l.loan_id)}` });
  }
  const rank: Record<MoneyKind, number> = { refund: 0, loan: 1, bill: 2, expire: 3 };
  // 끝난 일은 뒤로 보내, 칸이 좁을 때 할 일이 먼저 보여요.
  // 같은 이용권이 목록에 두 번 와도 달력에는 한 번만 올려요.
  return out.filter((e, i) => out.findIndex((o) => o.key === e.key) === i).sort((a, b) => a.date.localeCompare(b.date) || Number(a.done) - Number(b.done) || rank[a.kind] - rank[b.kind] || a.key.localeCompare(b.key));
}

/** 칸에 이름으로 보일 것과 접을 개수. 2개까지는 다 보이고, 3개부터는 2개 + 나머지 개수. */
export function dayCell(list: MoneyEvent[]): { show: MoneyEvent[]; more: number } {
  return { show: list.slice(0, PER_DAY), more: Math.max(0, list.length - PER_DAY) };
}
/** 오늘부터 며칠: 오늘 · 내일 · 3일 뒤 · 2일 지남 */
export function whenLabel(date: string, today: string): string {
  const n = Math.round((Date.parse(date) - Date.parse(today)) / 864e5);
  return n === 0 ? "오늘" : n === 1 ? "내일" : n > 0 ? `${n}일 뒤` : `${-n}일 지남`;
}
