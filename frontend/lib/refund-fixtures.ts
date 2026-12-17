// 백엔드 /api/refunds 없이 화면을 돌리는 연습용 자료(사용자 A · S01 · A필라테스 연남점).
// 상태마다 하나씩 두고, 요청·응답은 서버 계약(docs/refund-api.md)과 같은 모양입니다:
// GET → RefundView, confirm → RefundView, answer·receipts → Outcome, 버전 충돌 → 409 stale_terms.
// 안의 규칙은 화면 확인용 대역입니다. 실제 판정은 backend가 합니다.
import type { AnswerIn, ConfirmIn, Outcome, ReceiptIn, Refund, RefundContext, RefundReasonCode, RefundReply, RefundView } from "./refunds.ts";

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
    pending_terms: null,
    followups: [],
    ...over,
  };
}

// 서버는 검토 대기 약속의 조건(due_on · due_basis · amount)을 곧 후보로 보냅니다.
const candidateOf = (r: Partial<Refund>): Partial<Refund> => ({ status: "pending_review" as const, as_of: "2026-12-18", ...r,
  due_on: r.candidate?.due_on ?? null, due_basis: r.candidate?.due_basis ?? "unresolved", amount: r.candidate?.amount ?? null });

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
      receipts: [{ receipt_id: "rc-1", amount: 1000000, on: "2026-12-24", evidence_ref: "카드 취소 내역.png", evidence_hash: "fixture-1", status: "confirmed" }],
      receipt_version: 1, confirmed_received: 1000000, remaining: 920000,
      summary: "일부를 받았어요. 남은 금액을 계속 챙길게요.",
    }),
    base({
      refund_id: "rf-completed", as_of: "2026-12-26", status: "completed", decision: "ACTION", reasons: ["fully_received"],
      amount: 1920000, replies: [REPLY_DUE, REPLY_AMOUNT], source_refs: [REPLY_DUE.reply_id, REPLY_AMOUNT.reply_id],
      receipts: [
        { receipt_id: "rc-1", amount: 1000000, on: "2026-12-24", evidence_ref: "카드 취소 내역.png", evidence_hash: "fixture-1", status: "confirmed" },
        { receipt_id: "rc-2", amount: 920000, on: "2026-12-25", evidence_ref: "계좌 입금 내역.pdf", evidence_hash: "fixture-2", status: "confirmed" },
      ],
      receipt_version: 2, confirmed_received: 1920000, remaining: 0,
      summary: "증빙을 확인한 수령 금액이 업체가 안내한 금액에 닿았어요.",
    }),
    base({
      refund_id: "rf-pending-terms", as_of: "2026-12-22", decision: "ACTION", reasons: ["correction_received"],
      replies: [REPLY_DUE, { reply_id: "reply-a-1222", message_date: "2026-12-22", body: "안내드린 환불 일정이 1월 8일로 변경되었습니다.", due_quote: "1월 8일로 변경되었습니다", amount_quote: null, corrects_reply_id: REPLY_DUE.reply_id }],
      source_refs: [REPLY_DUE.reply_id],
      pending_terms: { reply_id: "reply-a-1222", due_on: "2027-01-08", due_basis: "explicit_date", amount: null, received_at: "2026-12-22T09:00:00+09:00" },
      summary: "업체가 기한을 1월 8일로 바꾼다고 알려 왔어요. 확인 전까지는 지금 조건으로 챙겨요.",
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
  extra: Record<string, unknown>;
  constructor(status: number, code: string, extra: Record<string, unknown> = {}) {
    super(code);
    this.status = status;
    this.code = code;
    this.extra = extra;
  }
}

let store = new Map<string, Refund>();
let seq = 0;
export function resetFixtures() {
  store = new Map(seeds().map((r) => [r.refund_id, r]));
  seq = 0;
}
resetFixtures();

const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v));
const at = (day: string) => `${day}T09:00:00+09:00`;
function find(id: string) {
  const r = store.get(id);
  if (!r) throw new FixtureError(404, "not_found");
  return r;
}
function expect(r: Refund, version: number) {
  if (version !== r.terms_version) throw new FixtureError(409, "stale_terms", { terms_version: r.terms_version, message: "조건이 바뀌었어요." });
}

/** 화면 모델로 들고 있는 연습용 상태 → 서버 응답 모양(RefundView). */
function toView(r: Refund): RefundView {
  return clone({
    refund: { refund_id: r.refund_id, owner_id: r.owner_id, origin_case_id: r.origin_case_id, pass_id: r.pass_id,
      counterparty_ref: r.counterparty_ref, request_confirmed: r.request_confirmed, amount: r.amount, due_on: r.due_on,
      due_basis: r.due_basis, terms_version: r.terms_version, receipt_version: r.receipt_version, status: r.status,
      receipts: r.receipts, source_refs: r.source_refs },
    confirmed_received: r.confirmed_received,
    remaining: r.remaining,
    pending_terms: r.pending_terms ?? null,
    followups: r.followups.map((f) => ({ draft_id: f.draft_id, refund_id: r.refund_id, terms_version: r.terms_version, body: f.body, status: f.status, created_at: at(f.created_on) })),
    latest_case: r.reasons.length ? { case_id: `rc-${r.refund_id}`, event_id: "fixture", refund_id: r.refund_id, decision: r.decision,
      reasons: r.reasons, summary: r.summary, checklist: r.checklist, artifact_ids: [], supersedes_case_id: null, created_at: at(r.as_of) } : null,
    replies: r.replies.map((x) => ({ reply_id: x.reply_id, message_date: x.message_date, reply_text: x.body, due_quote: x.due_quote ?? null,
      amount_quote: x.amount_quote ?? null, corrects_reply_id: x.corrects_reply_id ?? null, received_at: at(x.message_date) })),
    terms_history: r.terms_history.map((t) => ({ terms_version: t.version, due_on: t.due_on, due_basis: "relative_resolved" as const, amount: t.amount, reply_id: t.reply_id ?? null, replaced_at: at(t.replaced_on) })),
    reminder_enabled: r.remind_on_due ? null : false,
    last_asked_at: r.last_asked_on ? at(r.last_asked_on) : null,
    unused_value: r.unused_value ?? null,
    request_confirmed_at: r.request_confirmed_on ? at(r.request_confirmed_on) : null,
  });
}
function save(r: Refund) {
  store.set(r.refund_id, r);
  return r;
}
function outcome(r: Refund): Outcome {
  const view = toView(save(r));
  return { decision: r.decision, reasons: r.reasons, case: view.latest_case!, refund: view };
}

export const fixtureServer = {
  list: (): RefundView[] => Array.from(store.values()).map(toView),
  get: (id: string): RefundView => toView(find(id)),
  /** 서버가 주지 않는 화면 정보(업체 이름·요청서 준비일). 실제 모드에서는 이용권·사건 API에서 가져옵니다. */
  context: (id: string): RefundContext => {
    const r = find(id);
    return { business_name: r.business_name, request_drafted_on: r.request_drafted_on };
  },
  confirm(id: string, body: ConfirmIn): RefundView {
    const r = find(id);
    if (r.status === "completed" || r.status === "cancelled") throw new FixtureError(409, "not_confirmable", { status: r.status });
    expect(r, body.expected_terms_version);
    if (r.status === "active") {
      if (body.due_on || body.amount) throw new FixtureError(422, "invalid_override");
      if (!r.pending_terms) return toView(r);
      const t = r.pending_terms;
      return toView(save({ ...r, terms_version: r.terms_version + 1, due_on: t.due_on ?? r.due_on, amount: t.amount ?? r.amount, pending_terms: null,
        terms_history: [...r.terms_history, { version: r.terms_version, due_on: r.due_on, amount: r.amount, reply_id: r.source_refs.at(-1), replaced_on: r.as_of }],
        decision: "ACTION", reasons: ["correction_received"], summary: "바뀐 조건을 반영했어요." }));
    }
    if (!r.request_confirmed && !body.request_confirmed) throw new FixtureError(409, "request_unconfirmed");
    const due = body.due_on ?? r.due_on;
    if (!due) throw new FixtureError(409, "due_required");
    const reminder = body.reminder_enabled !== false;
    return toView(save({
      ...r, status: "active", request_confirmed: true, request_confirmed_on: r.request_confirmed_on ?? r.as_of,
      due_on: due, due_basis: due === r.due_on ? r.due_basis : "explicit_date",
      amount: body.amount ?? r.amount, remind_on_due: reminder, candidate: null, checklist: [],
      decision: reminder ? "ACTION" : "SILENT", reasons: reminder ? ["promise_candidate"] : ["reminder_off"],
      summary: "환불 약속으로 등록했어요.",
    }));
  },
  answer(id: string, body: AnswerIn): Outcome {
    const r = find(id);
    if (r.status === "completed") return outcome({ ...r, decision: "SILENT", reasons: ["already_completed"] });
    if (r.status !== "active") throw new FixtureError(409, "not_active", { status: r.status });
    expect(r, body.expected_terms_version);
    if (body.answer === "received") {
      if (body.receipt) return fixtureServer.receipts(id, body.receipt);
      return outcome({ ...r, decision: "HOLD", reasons: ["receipt_unverified"], checklist: ["입금·취소 내역 증빙"], summary: "받은 금액과 증빙을 기록해 주세요." });
    }
    if (body.answer === "not_received") {
      if (r.followups.some((f) => f.status === "pending_approval")) return outcome({ ...r, decision: "SILENT", reasons: ["duplicate_event"] });
      return outcome({ ...r, decision: "ACTION", reasons: ["not_received_followup"], last_asked_on: r.as_of, summary: "아직 받지 못했다고 기록했어요.",
        followups: [...r.followups, { draft_id: `fd-${++seq}`, status: "pending_approval", created_on: r.as_of,
          body: `${r.business_name} 담당자님께. ${r.due_on ? r.due_on.slice(5).replace("-", "월 ") + "일" : "안내해 주신 날짜"}까지 환불해 주신다고 안내받았는데 아직 입금이 확인되지 않아 문의드립니다. 처리 상황과 입금 예정일을 알려 주시면 감사하겠습니다.` }] });
    }
    if (!body.new_due_on) return outcome({ ...r, decision: "HOLD", reasons: ["due_unresolved"], checklist: ["업체가 새로 안내한 날짜"], summary: "새 기한을 알려 주세요." });
    const reasons: RefundReasonCode[] = body.new_due_on > r.as_of ? ["correction_received"] : ["correction_received", "receipt_check_due"];
    return outcome({
      ...r, due_on: body.new_due_on, due_basis: "explicit_date", terms_version: r.terms_version + 1,
      terms_history: [...r.terms_history, { version: r.terms_version, due_on: r.due_on, amount: r.amount, reply_id: r.source_refs.at(-1), replaced_on: r.as_of }],
      followups: r.followups.map((f) => f.status === "pending_approval" ? { ...f, status: "invalidated" as const } : f),
      decision: "ACTION", last_asked_on: null, reasons, summary: "새 기한으로 바꿨어요. 이전 기한의 알림은 쓰지 않아요.",
    });
  },
  receipts(id: string, body: ReceiptIn): Outcome {
    const r = find(id);
    if (r.status === "completed") return outcome({ ...r, decision: "SILENT", reasons: ["already_completed"] });
    if (r.status !== "active") throw new FixtureError(409, "not_active", { status: r.status });
    if (!(body.amount > 0) || !body.on || (!body.evidence_ref) !== (!body.evidence_hash)) throw new FixtureError(422, "invalid_receipt");
    const same = r.receipts.find((x) => x.receipt_id === body.receipt_id);
    if (same && (same.amount !== body.amount || same.on !== body.on || (same.evidence_hash && same.evidence_hash !== body.evidence_hash)))
      throw new FixtureError(409, "receipt_conflict", { receipt_id: body.receipt_id });
    if (body.evidence_hash && r.receipts.some((x) => x.receipt_id !== body.receipt_id && x.evidence_hash === body.evidence_hash))
      return outcome({ ...r, decision: "SILENT", reasons: ["duplicate_event"] });
    const status = body.evidence_hash ? "confirmed" as const : "pending" as const;
    const entry = { receipt_id: body.receipt_id, amount: body.amount, on: body.on, evidence_ref: body.evidence_ref ?? null, evidence_hash: body.evidence_hash ?? null, status };
    const receipts = same ? r.receipts.map((x) => x.receipt_id === body.receipt_id ? entry : x) : [...r.receipts, entry];
    const confirmed = receipts.filter((x) => x.status === "confirmed").reduce((s, x) => s + x.amount, 0);
    const next: Refund = { ...r, receipts, receipt_version: r.receipt_version + 1, confirmed_received: confirmed,
      remaining: r.amount == null ? null : Math.max(r.amount - confirmed, 0) };
    if (receipts.some((x) => x.status === "pending")) {
      return outcome({ ...next, decision: "HOLD", reasons: ["receipt_unverified"], checklist: ["입금·취소 내역 증빙"], summary: "증빙을 확인하기 전이라 받은 금액에 더하지 않았어요." });
    }
    if (r.amount == null) {
      return outcome({ ...next, decision: "HOLD", reasons: ["amount_unknown"], checklist: ["업체가 안내한 환불 금액"], summary: "업체가 안내한 금액을 몰라 완료로 바꾸지 않았어요." });
    }
    if (confirmed >= r.amount) {
      return outcome({ ...next, status: "completed", decision: "ACTION", reasons: ["fully_received"], checklist: [], summary: "증빙을 확인한 수령 금액이 업체가 안내한 금액에 닿았어요." });
    }
    return outcome({ ...next, decision: "ACTION", reasons: ["partial_receipt"], checklist: [], summary: "일부를 받았어요. 남은 금액을 계속 챙길게요." });
  },
};
