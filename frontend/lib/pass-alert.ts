// 내 약속 목록에서 이용권 한 장이 어디에 놓일지 정해요 (챙기는 중 · 이용 중 · 완료).
// 폐업 판단은 서버 closure_cases와 같은 규칙이에요: 정정으로 대체된 판단과 보류는 폐업으로 보지 않아요.
// 환불 상태는 GET /api/passes/refund-checks 값을 그대로 읽고, 새로 계산하지 않아요.
import type { RefundCheck } from "./api.ts";
import type { Case, Pass } from "./types.ts";

export type PassAlert =
  | { kind: "closure"; tone: "coral" | "amber"; label: string; refundOn: string | null }
  | { kind: "hold" }
  | { kind: "refunded"; received: number | null };

const day = (iso: string) => { const [, m, d] = iso.split("-").map(Number); return `${m}월 ${d}일`; };

/** 챙길 일이 없으면 undefined. refunded는 환불까지 끝난 이용권이라 '완료'로 가요. */
export function passAlert(p: Pass, cases: Case[], refunds: RefundCheck[], today: string): PassAlert | undefined {
  const replaced = new Set(cases.map((c) => c.supersedes_case_id).filter(Boolean));
  const mine = cases.filter((c) => c.pass_id === p.pass_id && !replaced.has(c.case_id));
  const hold = mine.some((c) => c.decision === "HOLD");
  const checks = refunds.filter((r) => r.pass_id === p.pass_id && r.status !== "superseded");
  const received = checks.find((r) => r.status === "received");
  if (received || p.resolutions?.some((r) => r.kind === "refund_received" && r.settles_all))
    return hold ? { kind: "hold" } : { kind: "refunded", received: received?.received_amount ?? null };
  const closures = mine.filter((c) => c.decision === "ACTION" && c.classification?.notice_type === "closure");
  if (!closures.length) return hold ? { kind: "hold" } : undefined;
  const check = checks.find((r) => closures.some((c) => c.case_id === r.case_id));
  return { kind: "closure", ...refundLabel(check, today) };
}

function refundLabel(c: RefundCheck | undefined, today: string): { tone: "coral" | "amber"; label: string; refundOn: string | null } {
  if (!c) return { tone: "coral", label: "운영 종료", refundOn: null };
  if (c.status === "not_received") return { tone: "coral", label: "환불 못 받음", refundOn: null };
  if (c.status === "partial") return { tone: "amber", label: "환불 일부 받음", refundOn: null };
  // 홈 '오늘 확인할 일'과 같은 기준: 약속한 날이 지났거나, 다시 여쭤보기로 한 날이 됐어요.
  const asks = c.status === "waiting" ? !!c.checked_event_id || c.expected_refund_on < today : !!c.snooze_until && c.snooze_until <= today;
  if (asks) return { tone: "coral", label: "환불 확인 필요", refundOn: null };
  return { tone: "amber", label: "환불 기다리는 중", refundOn: c.status === "waiting" ? `${day(c.expected_refund_on)} 환불 예정` : null };
}
