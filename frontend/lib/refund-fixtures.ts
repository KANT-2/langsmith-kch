// 백엔드 /api/refunds 없이 화면을 돌리는 연습용 자료(사용자 A · S01 · A필라테스 연남점).
// 상태마다 하나씩 두고, POST는 이 파일 안의 작은 대역 서버가 받아 서버 규칙(refund.py)을 흉내 냅니다.
// 이 대역 규칙은 화면 확인용입니다. 실제 판정은 backend가 합니다.
import type { AnswerBody, ConfirmBody, ReceiptBody, Refund, RefundReply } from "./refunds.ts";

const REPLY_DUE: RefundReply = {
  reply_id: "reply-a-1218",
  message_date: "2026-12-18",
  body: "안녕하세요, A필라테스 연남점입니다. 남은 수업 환불 요청 확인했습니다. 다음 주 금요일까지 환불해 드리겠습니다.",
  due_quote: "다음 주 금요일까지",
  amount_quote: null,
};
const REPLY_AMOUNT: RefundReply = {
  reply_id: "reply-a-1219",
  message_date: "2026-12-19",
  body: "환불 금액은 1,920,000원이며, 카드 취소와 계좌 입금으로 나뉘어 들어갈 수 있습니다.",
  due_quote: null,
  amount_quote: "1,920,000원",
};

function base(over: Partial<Refund>): Refund {
  return {
    refund_id: "rf",
    owner_id: "user-a",
    origin_case_id: "case-s01-a",
    pass_id: "pass-a",
    counterparty_ref: "biz-a-yeonnam",
    business_name: "A필라테스 연남점",
    request_confirmed: true,
    request_drafted_on: "2026-12-15",
    request_confirmed_on: "2026-12-16",
    amount: null,
    due_on: "2026-12-25",
    due_basis: "relative_resolved",
    terms_version: 1,
    receipt_version: 0,
    status: "active",
    receipts: [],
    source_refs: [REPLY_DUE.reply_id],
    as_of: "2026-12-19",
    decision: "SILENT",
    reasons: [],
    summary: "업체가 안내한 날짜를 기다리고 있어요.",
    checklist: [],
    unused_value: 1920000,
    confirmed_received: 0,
    remaining: null,
    replies: [REPLY_DUE],
    terms_history: [],
    remind_on_due: true,
    last_asked_on: null,
    candidate: null,
    ...over,
  };
}

const candidateOf = (r: Partial<Refund>) => ({ status: "pending_review" as const, due_on: null, due_basis: "unresolved" as const, as_of: "2026-12-18", ...r });

function seeds(): Refund[] {
  return [
    base(candidateOf({
      refund_id: "rf-candidate", decision: "ACTION", reasons: ["promise_candidate", "amount_unknown"],
      summary: "업체 답변에서 환불 약속 후보를 찾았어요.", checklist: ["업체가 안내한 환불 금액"],
      candidate: { reply_id: REPLY_DUE.reply_id, due_on: "2026-12-25", due_basis: "relative_resolved", amount: null },
    })),
    base(candidateOf({
      refund_id: "rf-hold-date", decision: "HOLD", reasons: ["due_unresolved"],
      summary: "날짜가 모호해 아직 등록하지 않았어요.", checklist: ["업체가 안내한 환불 날짜"],
      replies: [{ reply_id: "reply-a-1218b", message_date: "2026-12-18", body: "환불 요청 확인했습니다. 내부 처리되는 대로 최대한 빨리 환불해 드리겠습니다.", due_quote: "처리되는 대로", amount_quote: null }],
      source_refs: ["reply-a-1218b"],
      candidate: { reply_id: "reply-a-1218b", due_on: null, due_basis: "unresolved", amount: null },
    })),
    base(candidateOf({
      refund_id: "rf-hold-amount", decision: "HOLD", reasons: ["amount_conflict"],
      summary: "업체가 말한 금액이 계약 기준 금액과 달라요.", checklist: ["업체에 환불 금액 다시 확인하기"],
      replies: [{ reply_id: "reply-a-1218c", message_date: "2026-12-18", body: "2,400,000원 전액을 다음 주 금요일까지 환불해 드리겠습니다.", due_quote: "다음 주 금요일까지", amount_quote: "2,400,000원" }],
      source_refs: ["reply-a-1218c"],
      candidate: { reply_id: "reply-a-1218c", due_on: "2026-12-25", due_basis: "relative_resolved", amount: 2400000 },
    })),
    base(candidateOf({
      refund_id: "rf-hold-request", decision: "HOLD", reasons: ["request_unconfirmed", "promise_candidate"],
      request_confirmed: false, request_confirmed_on: null,
      summary: "모의 발송함 기록만 있어요. 실제로 요청했는지 확인이 필요해요.", checklist: ["업체에 직접 요청했는지"],
      candidate: { reply_id: REPLY_DUE.reply_id, due_on: "2026-12-25", due_basis: "relative_resolved", amount: null },
    })),
    base({ refund_id: "rf-scheduled", as_of: "2026-12-19" }),
    base({
      refund_id: "rf-awaiting", as_of: "2026-12-26", decision: "ACTION", reasons: ["receipt_check_due"],
      summary: "업체가 안내한 날짜가 지났어요. 수령 여부를 확인해 주세요.",
    }),
    base({
      refund_id: "rf-no-response", as_of: "2026-12-28", decision: "SILENT", reasons: ["already_asked_this_cycle"],
      last_asked_on: "2026-12-26", summary: "12월 26일에 여쭤본 뒤 답이 없어요. 같은 기한으로는 다시 알리지 않아요.",
    }),
    base({
      refund_id: "rf-partial", as_of: "2026-12-26", decision: "ACTION", reasons: ["partial_receipt"],
      amount: 1920000, replies: [REPLY_DUE, REPLY_AMOUNT], source_refs: [REPLY_DUE.reply_id, REPLY_AMOUNT.reply_id],
      receipts: [{ receipt_id: "rc-1", amount: 1000000, on: "2026-12-24", evidence_ref: "카드 취소 내역.png", status: "confirmed" }],
      receipt_version: 1, confirmed_received: 1000000, remaining: 920000,
      summary: "일부를 받았어요. 남은 금액을 계속 챙길게요.",
    }),
    base({
      refund_id: "rf-completed", as_of: "2026-12-26", status: "completed", decision: "ACTION", reasons: ["fully_received"],
      amount: 1920000, replies: [REPLY_DUE, REPLY_AMOUNT], source_refs: [REPLY_DUE.reply_id, REPLY_AMOUNT.reply_id],
      receipts: [
        { receipt_id: "rc-1", amount: 1000000, on: "2026-12-24", evidence_ref: "카드 취소 내역.png", status: "confirmed" },
        { receipt_id: "rc-2", amount: 920000, on: "2026-12-25", evidence_ref: "계좌 입금 내역.pdf", status: "confirmed" },
      ],
      receipt_version: 2, confirmed_received: 1920000, remaining: 0,
      summary: "증빙을 확인한 수령 금액이 업체가 안내한 금액에 닿았어요.",
    }),
    base({
      refund_id: "rf-corrected", as_of: "2026-12-23", due_on: "2026-12-31", due_basis: "explicit_date", terms_version: 2,
      decision: "ACTION", reasons: ["correction_received"],
      replies: [REPLY_DUE, { reply_id: "reply-a-1223", message_date: "2026-12-23", body: "연말 정산 일정 때문에 환불이 12월 31일까지로 늦어집니다. 양해 부탁드립니다.", due_quote: "12월 31일까지", amount_quote: null, corrects_reply_id: REPLY_DUE.reply_id }],
      source_refs: [REPLY_DUE.reply_id, "reply-a-1223"],
      terms_history: [{ version: 1, due_on: "2026-12-25", amount: null, reply_id: REPLY_DUE.reply_id, replaced_on: "2026-12-23" }],
      summary: "업체가 기한을 12월 31일로 바꿨어요. 이전 기한의 알림은 쓰지 않아요.",
    }),
  ];
}

export class FixtureError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string) {
    super(code);
    this.status = status;
    this.code = code;
  }
}

let store = new Map<string, Refund>();
export function resetFixtures() {
  store = new Map(seeds().map((r) => [r.refund_id, r]));
}
resetFixtures();

const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v));
function find(id: string) {
  const r = store.get(id);
  if (!r) throw new FixtureError(404, "not_found");
  return r;
}
function save(r: Refund) {
  store.set(r.refund_id, r);
  return clone(r);
}

export const fixtureServer = {
  list: (): Refund[] => Array.from(store.values()).map(clone),
  get: (id: string): Refund => clone(find(id)),
  confirm(id: string, body: ConfirmBody): Refund {
    const r = find(id);
    if (r.status !== "pending_review" || body.terms_version !== r.terms_version) throw new FixtureError(409, "stale");
    if (!body.due_on) throw new FixtureError(422, "due_required");
    const sameAsCandidate = r.candidate?.due_on === body.due_on;
    return save({
      ...r, status: "active", request_confirmed: true, request_confirmed_on: r.request_confirmed_on ?? r.as_of,
      due_on: body.due_on, due_basis: sameAsCandidate ? r.candidate!.due_basis : "explicit_date",
      amount: body.amount, remind_on_due: body.remind_on_due, candidate: null, checklist: [],
      decision: "SILENT", reasons: body.remind_on_due ? [] : ["reminder_off"],
      summary: "환불 약속으로 등록했어요.",
    });
  },
  answer(id: string, body: AnswerBody): Refund {
    const r = find(id);
    if (r.status !== "active" || body.terms_version !== r.terms_version) throw new FixtureError(409, "stale");
    if (body.answer === "not_yet") {
      return save({ ...r, decision: "ACTION", reasons: ["not_received_followup"], last_asked_on: r.as_of,
        summary: "아직 받지 못했다고 기록했어요." });
    }
    if (!body.new_due_on) throw new FixtureError(422, "due_required");
    const replies = body.reply_body?.trim()
      ? [...r.replies, { reply_id: `reply-user-${r.terms_version + 1}`, message_date: r.as_of, body: body.reply_body.trim(), corrects_reply_id: r.replies[r.replies.length - 1]?.reply_id ?? null }]
      : r.replies;
    return save({
      ...r, replies, due_on: body.new_due_on, due_basis: "explicit_date", terms_version: r.terms_version + 1,
      terms_history: [...r.terms_history, { version: r.terms_version, due_on: r.due_on, amount: r.amount, reply_id: r.replies[r.replies.length - 1]?.reply_id, replaced_on: r.as_of }],
      decision: "ACTION", last_asked_on: null,
      reasons: body.new_due_on > r.as_of ? ["correction_received"] : ["correction_received", "receipt_check_due"],
      summary: "새 기한으로 바꿨어요. 이전 기한의 알림은 쓰지 않아요.",
    });
  },
  receipts(id: string, body: ReceiptBody): Refund {
    const r = find(id);
    if (r.status !== "active" || body.receipt_version !== r.receipt_version) throw new FixtureError(409, "stale");
    if (!(body.amount > 0) || !body.on) throw new FixtureError(422, "invalid_receipt");
    const receipts = [...r.receipts, { receipt_id: `rc-${r.receipt_version + 1}`, amount: body.amount, on: body.on,
      evidence_ref: body.evidence_name, status: body.evidence_name ? "confirmed" as const : "pending" as const }];
    const confirmed = receipts.filter((x) => x.status === "confirmed").reduce((s, x) => s + x.amount, 0);
    const next: Refund = { ...r, receipts, receipt_version: r.receipt_version + 1, confirmed_received: confirmed,
      remaining: r.amount == null ? null : Math.max(r.amount - confirmed, 0) };
    if (receipts.some((x) => x.status === "pending")) {
      return save({ ...next, decision: "HOLD", reasons: ["receipt_unverified"], checklist: ["입금·취소 내역 증빙"], summary: "증빙을 확인하기 전이라 받은 금액에 더하지 않았어요." });
    }
    if (r.amount == null) {
      return save({ ...next, decision: "HOLD", reasons: ["amount_unknown"], checklist: ["업체가 안내한 환불 금액"], summary: "업체가 안내한 금액을 몰라 완료로 바꾸지 않았어요." });
    }
    if (confirmed >= r.amount) {
      return save({ ...next, status: "completed", decision: "ACTION", reasons: ["fully_received"], checklist: [], summary: "증빙을 확인한 수령 금액이 업체가 안내한 금액에 닿았어요." });
    }
    return save({ ...next, decision: "ACTION", reasons: ["partial_receipt"], checklist: [], summary: "일부를 받았어요. 남은 금액을 계속 챙길게요." });
  },
};
