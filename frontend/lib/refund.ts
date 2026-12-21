// H9 환불 받았는지 확인 (S17). 서버 모양: GET /api/cases/{id}/refund-plan → RefundCheck.
// "일부만 받았어요"는 해결이 아니에요 — 남은 금액을 계속 챙겨요.
import type { RefundCheck } from "./api.ts";

export type RefundStage = "none" | "scheduled" | "asking" | "received" | "partial" | "not_received" | "later" | "superseded";
export type RefundView = { stage: RefundStage; tone: "forest" | "amber" | "coral" | "line"; title: string; sub: string;
  resolved: boolean; canAnswer: boolean; canReplan: boolean };

// 카드의 금액 표기(192만 원)와 같은 모양으로 맞춰요. 만 원 단위로 안 떨어지면 원 단위 그대로.
const won = (n: number | null | undefined) => n == null ? "확인 필요"
  : n >= 10000 && n % 10000 === 0 ? `${(n / 10000).toLocaleString("ko-KR")}만 원` : `${n.toLocaleString("ko-KR")}원`;
const day = (d: string | null | undefined) => d ? d.replaceAll("-", ".") : "미정";

export function refundView(c: RefundCheck | null): RefundView {
  if (!c) return { stage: "none", tone: "line", title: "환불 예정일을 아직 몰라요", sub: "가게가 약속한 환불 날짜를 적어 두면, 그날이 지났을 때 받았는지 여쭤볼게요.", resolved: false, canAnswer: false, canReplan: true };
  switch (c.status) {
    case "received":
      return { stage: "received", tone: "forest", title: "환불을 다 받았어요", sub: `받은 금액 ${won(c.received_amount)} · 이 약속은 해결로 기록했고, 이후 같은 소식은 조용히 넘겨요.`, resolved: true, canAnswer: false, canReplan: false };
    case "partial":
      return { stage: "partial", tone: "amber", title: `일부만 받았어요 · 남은 ${won(c.remaining_amount)}`, sub: `지금까지 ${won(c.received_amount)} 받았어요. 아직 해결이 아니라 남은 금액을 계속 챙길게요.`, resolved: false, canAnswer: true, canReplan: true };
    case "not_received":
      return { stage: "not_received", tone: "coral", title: "아직 못 받았어요", sub: "받지 못한 걸로 기록했어요. 아래 순서로 다음 행동을 고를 수 있어요. 새 예정일을 받으면 다시 적어 주세요.", resolved: false, canAnswer: true, canReplan: true };
    case "later":
      return { stage: "later", tone: "line", title: `${day(c.snooze_until)}에 다시 여쭤볼게요`, sub: "확인되지 않은 건 받지 못한 것과 달라요. 그 전에 확인되면 지금 바로 답해도 돼요.", resolved: false, canAnswer: true, canReplan: true };
    case "superseded":
      return { stage: "superseded", tone: "line", title: "정정 공지로 새 사건이 생겼어요", sub: "이 사건의 예정일은 더 묻지 않아요. 최신 사건에서 확인해 주세요.", resolved: false, canAnswer: false, canReplan: false };
    default:
      return c.checked_event_id
        ? { stage: "asking", tone: "amber", title: `약속한 날(${day(c.expected_refund_on)})이 지났어요`, sub: "계좌는 보지 않아요. 받으셨는지 알려 주세요.", resolved: false, canAnswer: true, canReplan: true }
        : { stage: "scheduled", tone: "line", title: `약속한 날(${day(c.expected_refund_on)})이 지나면 여쭤볼게요`, sub: "그때까지는 조용히 기다려요. 날짜가 바뀌면 고쳐 주세요.", resolved: false, canAnswer: false, canReplan: true };
  }
}

/** 일부 환불 금액 확인. 문제가 있으면 이유, 괜찮으면 null. */
export function partialProblem(raw: string, expected: number | null): string | null {
  const n = Number(raw.replace(/[^\d]/g, ""));
  if (!raw.trim() || !Number.isFinite(n) || n <= 0) return "받은 금액을 적어 주세요.";
  if (expected != null && n > expected) return `계약 기준 금액(${won(expected)})보다 클 수 없어요.`;
  if (expected != null && n === expected) return "다 받았다면 ‘네, 다 받았어요’를 눌러 주세요.";
  return null;
}

export const REPLY_LABEL = { received: "네, 다 받았어요", partial: "일부만 받았어요", not_received: "아직 못 받았어요", later: "잘 모르겠어요 · 3일 뒤에" } as const;
