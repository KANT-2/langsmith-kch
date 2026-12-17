// Generated from docs/schemas/*.schema.json. Run: node scripts/generate-types.mjs
export type Business = {
  "business_id": string;
  "name": string;
  "branch"?: string | null;
  "biz_reg_no"?: string | null;
};

export type Case = {
  "case_id": string;
  "pass_id": string;
  "notice_id": string;
  "decision": Decision;
  "reasons": (ReasonCode)[];
  "summary": string;
  "classification"?: NoticeClassification | null;
  "money"?: MoneySummary | null;
  "routes"?: (Route)[];
  "excluded_routes"?: (ExcludedRoute)[];
  "checklist"?: (string)[];
  "draft_ids"?: (string)[];
  "supersedes_case_id"?: string | null;
  "created_at": string;
};

export type Citation = {
  "citation_id": string;
  "source_id": string;
  "article": string;
  "quote": string;
  "source_version"?: string | null;
};

export type Contract = {
  "product_name": string;
  "total_sessions": number | null;
  "price": number | null;
  "signed_on": string;
  "expires_on"?: string | null;
  "prepayment_guarantee"?: GuaranteeStatus;
  "clauses"?: (ContractClause)[];
  "version"?: number;
};

export type ContractClause = {
  "clause_id": string;
  "title": string;
  "text": string;
};

export type Decision = "ACTION" | "SILENT" | "HOLD";

export type Draft = {
  "draft_id": string;
  "case_id": string;
  "route": Route;
  "title": string;
  "body": string;
  "citations"?: (Citation)[];
  "evidence"?: (EvidenceItem)[];
  "missing_info"?: (string)[];
  "status"?: DraftStatus;
  "origin"?: DraftOrigin;
  "supersedes_draft_id"?: string | null;
  "snapshot": VersionSnapshot;
  "created_at": string;
};

export type DraftOrigin = "writer" | "user_edit";

export type DraftStatus = "pending_approval" | "approved" | "mock_sent" | "rejected" | "invalidated" | "superseded";

export type EvidenceItem = {
  "label": string;
  "source_ref"?: string | null;
};

export type ExcludedRoute = {
  "route": Route;
  "reason": string;
};

export type GuaranteeStatus = "unknown" | "not_stated" | "stated" | "verified";

export type Installment = {
  "months": number;
  "paid_count": number;
  "next_billing_on"?: string | null;
};

export type Member = {
  "member_id": string;
  "display_name": string;
};

export type MoneySummary = {
  "unused_value"?: number | null;
  "remaining_installment_principal"?: number | null;
  "next_billing_on"?: string | null;
  "remaining_sessions"?: number | null;
  "basis"?: string;
};

export type Notice = {
  "notice_id": string;
  "business_id"?: string | null;
  "branch_text"?: string | null;
  "channel": NoticeChannel;
  "received_at": string;
  "body": string;
  "content_hash"?: string | null;
  "corrects_notice_id"?: string | null;
};

export type NoticeChannel = "group_chat" | "sms" | "manual" | "replay" | "status_lookup";

export type NoticeClassification = {
  "notice_type": NoticeType;
  "effective_on"?: string | null;
  "ends_on"?: string | null;
  "successor_name"?: string | null;
  "is_official": boolean;
  "evidence_quote": string;
};

export type NoticeType = "closure" | "suspension" | "transfer" | "rumor" | "other";

export type OutboxItem = {
  "outbox_id": string;
  "draft_id": string;
  "route": Route;
  "saved_at": string;
};

export type Pass = {
  "pass_id": string;
  "member": Member;
  "business": Business;
  "contract": Contract;
  "payment": Payment;
  "usage": Usage;
  "resolutions"?: (Resolution)[];
};

export type Payment = {
  "method": PaymentMethod;
  "amount": number;
  "paid_on": string;
  "card_label"?: string | null;
  "installment"?: Installment | null;
};

export type PaymentMethod = "card_installment" | "card_lump_sum" | "bank_transfer" | "cash";

export type ProgressEvent = {
  "step": ProgressStep;
  "case_id"?: string | null;
  "at": string;
  "detail"?: string;
};

export type ProgressStep = "event.received" | "precheck.done" | "contract.read" | "rules.search" | "verify.done" | "draft.ready" | "case.done" | "case.error";

export type ReasonCode = "backlog_at_start" | "already_resolved" | "duplicate_notice" | "other_branch" | "no_remaining_sessions" | "short_suspension_no_impact" | "not_relevant" | "missing_notice_source" | "missing_contract_info" | "status_conflict" | "citation_not_verified" | "branch_unclear" | "closure_with_remaining" | "correction_received" | "status_closed_no_notice" | "newer_notice_exists";

export type Record = {
  "record_id": string;
  "case_id"?: string | null;
  "kind": RecordKind;
  "at": string;
  "message": string;
};

export type RecordKind = "notice_received" | "decided" | "draft_ready" | "approved" | "rejected" | "invalidated" | "edited" | "mock_sent";

export type RequestWriterInput = {
  "case": Case;
  "pass_record": Pass;
  "routes": (Route)[];
  "excluded_routes"?: (ExcludedRoute)[];
  "citations"?: (Citation)[];
  "checklist"?: (string)[];
};

export type RequestWriterOutput = {
  "drafts": (WriterDraft)[];
};

export type Resolution = {
  "kind": ResolutionKind;
  "route": Route;
  "settles_all"?: boolean;
  "recorded_at": string;
  "note"?: string;
};

export type ResolutionKind = "refund_received" | "installment_stopped" | "successor_accepted" | "claim_filed";

export type Route = "card_company" | "business" | "consumer_agency" | "successor" | "guarantor";

export type Usage = {
  "used_sessions": number | null;
  "last_used_on"?: string | null;
};

export type VersionSnapshot = {
  "notice_hash": string;
  "latest_notice_id": string;
  "contract_version": number;
  "pass_hash": string;
};

export type WriterDraft = {
  "route": Route;
  "title": string;
  "body": string;
  "citation_ids"?: (string)[];
  "evidence"?: (EvidenceItem)[];
  "missing_info"?: (string)[];
};
