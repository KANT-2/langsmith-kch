// 환불 달력 (H9 · S17 위). 종이 장부 달력에 적던 "돌려받을 돈"을 날짜 칸에 올려요.
// 데이터는 GET /api/passes/refund-checks 의 RefundCheck 그대로 — 새 API·새 저장·AI 호출 없음.
// 상태·금액 해석은 H9 화면(lib/refund.ts refundView, 환불 확인 화면)과 같은 규칙을 따라요.
import type { RefundCheck } from "./api.ts";

export type CalKind = "scheduled" | "asking" | "partial" | "not_received" | "later" | "received" | "prior";
export type CalTone = "forest" | "amber" | "coral" | "line" | "ink";
export type CalEntry = {
  key: string;
  case_id: string;
  pass_id: string;
  /** 달력 칸 날짜 YYYY-MM-DD */
  date: string;
  kind: CalKind;
  tone: CalTone;
  label: string;
  /** 아직 받을 돈 (일부 받은 뒤에는 남은 금액). 모르면 null */
  due: number | null;
  received: number | null;
  /** 받기로 했던 날 (later는 date가 다시 묻는 날이라 따로 둬요) */
  promised_on: string;
  resolved: boolean;
  /** 일부 받은 뒤 새 예정일로 다시 챙기는 중 */
  carried: boolean;
};

/** ISO 시각 → 한국 날짜 YYYY-MM-DD */
export function kstDay(iso: string): string {
  return new Date(iso).toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });
}

/**
 * 환불 확인 문서들을 달력 칸으로 바꿔요.
 * - 정정·대체된 건(superseded)은 숨겨요 — 최신 사건 쪽에만 보여요.
 * - 받은 건(received)은 받은 날에 흐리게 남겨요.
 * - 일부 받은 뒤 새 예정일을 적은 건은 남은 금액을 새 예정일 칸에 올려요 (H9 화면과 같은 값).
 * - 응답 뒤 바뀐 예전 예정일은 "prior"로 남겨요 (서버가 응답 뒤 변경만 기록해서, 응답 전 변경은 남지 않아요).
 */
export function calendarEntries(checks: RefundCheck[]): CalEntry[] {
  const out: CalEntry[] = [];
  for (const c of checks) {
    if (c.status === "superseded") continue;
    const carried = c.received_amount != null && c.received_amount > 0 && c.status !== "received";
    const due = c.status === "received" ? 0 : carried || c.status === "partial" ? c.remaining_amount : c.expected_refund_amount;
    const base = { case_id: c.case_id, pass_id: c.pass_id, received: c.received_amount, promised_on: c.expected_refund_on, carried };
    let e: Omit<CalEntry, keyof typeof base | "key">;
    switch (c.status) {
      case "received":
        e = { date: c.responded_at ? kstDay(c.responded_at) : c.expected_refund_on, kind: "received", tone: "forest", label: "다 받음", due: 0, resolved: true };
        break;
      case "partial":
        e = { date: c.expected_refund_on, kind: "partial", tone: "amber", label: "일부만 받음", due, resolved: false };
        break;
      case "not_received":
        e = { date: c.expected_refund_on, kind: "not_received", tone: "coral", label: "못 받음", due, resolved: false };
        break;
      case "later":
        e = { date: c.snooze_until ?? c.expected_refund_on, kind: "later", tone: "line", label: "다시 묻는 날", due, resolved: false };
        break;
      default:
        e = c.checked_event_id
          ? { date: c.expected_refund_on, kind: "asking", tone: "amber", label: "받으셨나요?", due, resolved: false }
          : { date: c.expected_refund_on, kind: "scheduled", tone: carried ? "amber" : "ink", label: carried ? "남은 돈 확인일" : "환불 확인일", due, resolved: false };
    }
    out.push({ ...base, ...e, key: `${c.case_id}:${e.kind}:${e.date}` });
    const seen = new Set([e.date, c.expected_refund_on]);
    for (const h of c.history) {
      if (!h.expected_refund_on || seen.has(h.expected_refund_on)) continue;
      seen.add(h.expected_refund_on);
      out.push({ ...base, key: `${c.case_id}:prior:${h.expected_refund_on}`, date: h.expected_refund_on, kind: "prior", tone: "line",
        label: "바뀌기 전 예정일", due: null, received: h.received_amount, promised_on: h.expected_refund_on, resolved: true, carried: false });
    }
  }
  return out.sort((a, b) => a.date.localeCompare(b.date) || a.case_id.localeCompare(b.case_id));
}

/** 한 달 칸 (일요일 시작). 빈칸은 null. month는 1–12. */
export function monthGrid(year: number, month: number): (string | null)[][] {
  const first = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const days = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const cells: (string | null)[] = Array(first).fill(null);
  for (let d = 1; d <= days; d++) cells.push(`${year}-${String(month).padStart(2, "0")}-${String(d).padStart(2, "0")}`);
  while (cells.length % 7) cells.push(null);
  const weeks: (string | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

export function shiftMonth(ym: { y: number; m: number }, by: number): { y: number; m: number } {
  const n = ym.y * 12 + (ym.m - 1) + by;
  return { y: Math.floor(n / 12), m: (n % 12) + 1 };
}

/** 장부 요약: 아직 받을 돈 합계 · 확인이 필요한 건 · 받은 돈 합계 */
export function ledgerSummary(entries: CalEntry[]) {
  const live = entries.filter((e) => e.kind !== "prior" && !e.resolved);
  const done = entries.filter((e) => e.kind === "received");
  const sum = (xs: (number | null)[]) => xs.reduce<number>((s, x) => s + (x ?? 0), 0);
  return {
    open: live.length,
    due: sum(live.map((e) => e.due)),
    unknownDue: live.some((e) => e.due == null),
    attention: live.filter((e) => e.kind === "asking" || e.kind === "not_received" || e.kind === "partial").length,
    received: sum([...done.map((e) => e.received), ...live.map((e) => e.received)]),
  };
}

/** 처음 보여 줄 달: 오늘 이후 가장 가까운 챙길 날의 달. 없으면 오늘 달. */
export function initialMonth(entries: CalEntry[], today: string): { y: number; m: number } {
  const next = entries.find((e) => e.kind !== "prior" && !e.resolved && e.date >= today);
  const d = (next?.date ?? today).split("-").map(Number);
  return { y: d[0], m: d[1] };
}
