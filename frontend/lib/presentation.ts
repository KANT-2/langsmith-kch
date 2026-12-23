import type { Draft, Route } from "./types.ts";
import { formatMoney } from "./copy.ts";
export const ROUTE_LABEL: { [key in Route]: string } = { card_company: "카드사", business: "센터", consumer_agency: "소비자원", successor: "승계 업체", guarantor: "보증기관" };
export const DRAFT_LABEL = { pending_approval: "검토 대기", approved: "저장 중", mock_sent: "모의 보낸 편지함에 저장됨", rejected: "보내지 않음", invalidated: "이제 쓸 수 없어요", superseded: "새 요청서로 바뀜" };
export const moneyLabel = (value: number | null | undefined) => value == null ? "확인 필요" : formatMoney(value);
export const isPending = (draft: Draft) => (draft.status ?? "pending_approval") === "pending_approval";
export function missingLabel(value: string) {
  const labels: { [key: string]: string } = { "contract.total_sessions": "계약서의 전체 이용 횟수", "contract.price": "계약서의 결제 금액", "usage.used_sessions": "현재까지 이용한 횟수" };
  return labels[value] || value;
}

export function holdTitle(reasons: readonly string[]) {
  return reasons.includes("execution_failed")
    ? "요청서가 만들어지지 않아 승인하거나 보낼 수 없어요."
    : "확인할 자료가 더 필요해요.";
}
export const canApprove = (draft: Draft) =>
  isPending(draft) && !!draft.citations?.length && !draft.missing_info?.length;

export const invalidatePending = (drafts: Draft[]): Draft[] =>
  drafts.map(d => isPending(d) ? { ...d, status: "invalidated" } : d);
