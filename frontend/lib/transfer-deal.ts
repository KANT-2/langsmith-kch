// 양도·양수 진행 기록: 서버(backend/app/api/transfer_deals.py) 응답 모양과 화면용 순수 도우미.
import { ApiError, errorMessage, request } from "./api.ts";

export type DealStatus = "NEGOTIATING" | "AGREED" | "IN_PROGRESS" | "HANDOVER_PENDING" | "COMPLETED" | "CANCELLED";
export type DealRole = "seller" | "buyer";
export type CancelReason = "center_refused" | "terms_not_met" | "no_contact" | "changed_mind";
export type DealTerms = { price: number | null; fee: number | null; fee_payer: DealRole | null; remaining_sessions: number | null;
  expires_on: string | null; handover_on: string | null; center_consent: boolean | null };
export type DealChecks = { paid_amount: number; registered_on: string | null; usable_on: string | null };
export type Deal = { deal_id: string; version: number; role: DealRole; title: string; pass_id: string | null; listing_id: string | null; demo_listing: boolean;
  terms: DealTerms; terms_version: number; agreed: { me: number | null; other: number | null }; checks: DealChecks;
  status: DealStatus; status_label: string; closed: { status: DealStatus; reason: CancelReason | null; at: string } | null;
  money: { buyer_total: number | null; seller_net: number | null; paid_amount: number; unpaid_amount: number | null; price_per_session: number | null };
  missing_terms: { code: string; label: string }[]; changed_since_agreed: string[]; warnings: string[]; note: string; created_at: string };

const base = "/api/transfer-deals";
const at = (d: Deal, action: string) => `${base}/${encodeURIComponent(d.deal_id)}/${action}`;
const send = (d: Deal, action: string, method: "POST" | "PATCH", body: object = {}) =>
  request<Deal>(at(d, action), { method, body: JSON.stringify({ expected_version: d.version, ...body }) });

export const deals = {
  list: (signal?: AbortSignal) => request<{ items: Deal[]; count: number }>(base, { signal }),
  get: (id: string, signal?: AbortSignal) => request<Deal>(`${base}/${encodeURIComponent(id)}`, { signal }),
  start: (from: { pass_id: string } | { listing_id: string }) => request<Deal>(base, { method: "POST", body: JSON.stringify(from) }),
  terms: (d: Deal, terms: Partial<DealTerms>) => send(d, "terms", "PATCH", terms),
  agree: (d: Deal, party: "me" | "other") => send(d, "agree", "POST", { party, terms_version: d.terms_version }),
  checks: (d: Deal, checks: Partial<DealChecks>) => send(d, "checks", "PATCH", checks),
  complete: (d: Deal) => send(d, "complete", "POST"),
  cancel: (d: Deal, reason: CancelReason) => send(d, "cancel", "POST", { reason }),
};

/** 이 기능의 서버 안내문은 화면 말투로 쓴 것이라 그대로 보여요. 형식 오류(배열)나 연결 실패는 공통 안내로 바꿔요. */
export function dealError(e: unknown): string {
  return e instanceof ApiError && e.data.error && typeof e.data.detail === "string" ? e.data.detail : errorMessage(e);
}

export const CANCEL_LABEL: Record<CancelReason, string> = { center_refused: "센터가 명의 변경을 거절했어요", terms_not_met: "조건이 맞지 않아요",
  no_contact: "상대방과 연락이 안 돼요", changed_mind: "마음이 바뀌었어요" };

export type DealStep = { key: string; title: string; state: "done" | "mine" | "next"; detail?: string };
const money = (n: number) => `${n.toLocaleString("ko-KR")}원`;

/** 진행 순서 5단계. 명의 변경과 입금은 순서가 바뀔 수 있어 서로를 끝난 것으로 치지 않아요. */
export function dealSteps(d: Deal): DealStep[] {
  const buyer = d.role === "buyer", price = d.terms.price ?? 0;
  const agreed = d.agreed.me === d.terms_version && d.agreed.other === d.terms_version;
  const paid = agreed && d.checks.paid_amount >= price;
  const rows: [string, string, boolean, string | undefined][] = [
    ["terms", "조건 정하고 서로 동의하기", agreed, agreed ? undefined : d.agreed.me === d.terms_version ? "상대방 동의가 남았어요" : undefined],
    ["paid", buyer ? "거래 대금 보내기" : "거래 대금 받기", paid,
      d.checks.paid_amount ? `${money(d.checks.paid_amount)} / ${money(price)}` : undefined],
    ["registered", "센터에서 명의 바꾸기", !!d.checks.registered_on, d.checks.registered_on ?? undefined],
    ["usable", buyer ? "내 이름으로 이용되는지 확인하기" : "구매자가 이용할 수 있는지 확인하기", !!d.checks.usable_on, d.checks.usable_on ?? undefined],
    ["done", "기록 마치기", d.status === "COMPLETED", undefined],
  ];
  const first = d.closed ? -1 : rows.findIndex((r) => !r[2]);
  return rows.map(([key, title, done, detail], i) => ({ key, title, state: done ? "done" : i === first ? "mine" : "next", detail }));
}

/** 거래 대금 한 줄. 수수료나 부담할 사람을 모르면 합계를 지어내지 않아요. */
export function totalLine(d: Deal): string {
  const n = d.role === "buyer" ? d.money.buyer_total : d.money.seller_net;
  return n == null ? "수수료를 정하면 계산해요" : n >= 10000 && n % 10000 === 0 ? `${(n / 10000).toLocaleString("ko-KR")}만 원` : money(n);
}
