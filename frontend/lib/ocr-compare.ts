// 계약서 OCR 비교 화면 도우미 (2026-12-22). OCR 상태·불확실 필드·좌표를 화면 말로 옮긴다.
// 실제 OCR이 실행되지 않은 규칙/텍스트층 결과를 "인식 성공"처럼 보여 주지 않는다.
import type { PassForm } from "./pass-form.ts";

export type FieldMeta = {
  present: boolean; uncertain: boolean; reason: string | null; confidence: number | null; source: string;
  page: number | null; char_start: number | null; char_end: number | null; bbox: number[] | null;
};
export type FieldEvidence = { field: string; value: unknown; page: number; char_start: number; char_end: number;
  matched_text: string; bbox: number[] | null; page_width: number | null; page_height: number | null; confidence: number | null };
export type OcrLine = { text: string; bbox: number[] | null; confidence?: number | null; char_start?: number | null; char_end?: number | null };
export type OcrPage = { page: number; text: string; source?: string; ocr_status?: string | null; engine?: string | null;
  width?: number | null; height?: number | null; lines?: OcrLine[] };
export type OcrQuality = { status?: string; applied?: string[]; exif_rotated?: boolean; resized?: boolean; blur_score?: number;
  is_blurry?: boolean; possibly_cropped?: boolean; retake_recommended?: boolean; warnings?: string[]; processed_size?: number[]; note?: string };
export type OcrInfo = { status?: string | null; engine?: string | null; measured?: boolean; verified?: boolean; external?: boolean;
  charged?: boolean; consent_external?: boolean; model?: string | null };

export const FIELD_TO_FORM: { [path: string]: keyof PassForm } = {
  "business.name": "name", "business.branch": "branch", "contract.product_name": "product",
  "contract.total_sessions": "sessions", "contract.price": "price", "contract.signed_on": "signedOn",
  "contract.expires_on": "expiresOn", "payment.method": "method", "payment.amount": "amount",
  "payment.paid_on": "paidOn", "payment.installment.months": "months",
  "payment.installment.paid_count": "paidCount", "payment.installment.next_billing_on": "nextBilling",
  "usage.used_sessions": "used",
};
export const FORM_TO_FIELD: { [key in keyof PassForm]?: string } = Object.fromEntries(
  Object.entries(FIELD_TO_FORM).map(([path, key]) => [key, path]),
);
export const FIELD_TITLE: { [path: string]: string } = {
  "business.name": "업체 이름", "business.branch": "지점", "business.biz_reg_no": "사업자등록번호",
  "contract.product_name": "상품 이름", "contract.total_sessions": "총 횟수", "contract.price": "계약 금액",
  "contract.signed_on": "계약일", "contract.expires_on": "만료일", "payment.method": "결제 방식",
  "payment.amount": "결제 금액", "payment.paid_on": "결제일", "payment.card_label": "카드사",
  "payment.installment.months": "할부 개월 수", "payment.installment.paid_count": "납부 회차",
  "payment.installment.next_billing_on": "다음 청구일", "usage.used_sessions": "사용 횟수", "usage.last_used_on": "마지막 이용일",
};

export const REASON_LABEL: { [reason: string]: string } = {
  missing: "문서에서 못 읽었어요 — 직접 채워 주세요",
  low_confidence: "인식 신뢰도가 낮아요 — 원문과 꼭 대조해 주세요",
  unverified_not_ocr: "규칙 추출이라 실제 OCR이 아니에요 — 원문과 대조해 주세요",
  unverified_not_located: "원문에서 이 값을 찾지 못했어요 — 확인해 주세요",
  not_located_in_source: "원문에서 이 값을 찾지 못했어요 — 확인해 주세요",
  unverified_no_source: "원문이 저장되지 않았어요 — 직접 확인해 주세요",
};

export function fieldNote(path: string | undefined, meta?: { [path: string]: FieldMeta } | null): string {
  if (!path || !meta?.[path]) return "";
  const m = meta[path];
  return m.uncertain && m.reason ? REASON_LABEL[m.reason] ?? "확인이 필요해요" : "";
}

export function uncertainFormKeys(meta?: { [path: string]: FieldMeta } | null): (keyof PassForm)[] {
  if (!meta) return [];
  const out: (keyof PassForm)[] = [];
  for (const [path, m] of Object.entries(meta)) {
    const key = FIELD_TO_FORM[path];
    if (key && m.uncertain && !out.includes(key)) out.push(key);
  }
  return out;
}

export function uncertainFormNotes(meta?: { [path: string]: FieldMeta } | null): { [key in keyof PassForm]?: string } {
  const out: { [key in keyof PassForm]?: string } = {};
  if (!meta) return out;
  for (const [path, m] of Object.entries(meta)) {
    const key = FIELD_TO_FORM[path];
    if (key && m.uncertain) out[key] = fieldNote(path, meta);
  }
  return out;
}

export function uncertainSummary(meta?: { [path: string]: FieldMeta } | null): { path: string; label: string; note: string }[] {
  if (!meta) return [];
  return Object.entries(meta).filter(([, m]) => m.uncertain).map(([path, m]) => ({
    path, label: FIELD_TITLE[path] ?? path, note: m.reason ? REASON_LABEL[m.reason] ?? "확인이 필요해요" : "확인이 필요해요",
  }));
}

export type StatusChip = { label: string; tone: "forest" | "amber" | "coral" | "line"; honest: string; isRealOcr: boolean };

/** OCR 상태를 화면 칩/설명으로. 실제 OCR이 아니면 절대 "인식 성공"으로 표시하지 않는다. */
export function ocrStatusInfo(intake: { parser?: string; ocr_status?: string | null; ocr_engine?: string | null;
  ocr_measured?: boolean; ocr?: OcrInfo | null }): StatusChip {
  const status = intake.ocr_status ?? intake.ocr?.status ?? null;
  const measured = Boolean(intake.ocr_measured ?? intake.ocr?.measured);
  const engine = intake.ocr_engine ?? intake.ocr?.engine ?? intake.parser ?? "";
  const external = Boolean(intake.ocr?.external);
  if (status === "recognized" || (measured && status == null)) {
    return { label: `실제 OCR로 읽음 (${engine || "OCR"}${external ? " · 외부 전송 동의됨" : " · 로컬"})`, tone: "forest",
      honest: "실제 OCR 엔진이 사진·스캔 글자를 읽었어요. 값은 그래도 원문과 대조해 주세요.", isRealOcr: true };
  }
  if (status === "text_layer") {
    return { label: "PDF 글자층 추출 (실제 OCR 아님)", tone: "amber",
      honest: "디지털 PDF에 들어 있던 글자를 규칙으로 뽑았어요. 사진/스캔 OCR은 실행되지 않았어요.", isRealOcr: false };
  }
  if (status === "stub_text" || status == null) {
    return { label: "규칙으로 읽음 (실제 OCR 아님)", tone: "amber",
      honest: "규칙 기반으로 글자를 뽑았어요. 실제 OCR/Vision은 실행되지 않았어요.", isRealOcr: false };
  }
  if (status === "ocr_pending") {
    return { label: "실제 OCR 미실행 — 사진 글자를 읽지 못했어요", tone: "coral",
      honest: "OCR 엔진이 실행되지 않아 이 사진은 읽지 않았어요. 직접 입력하거나 OCR 엔진을 설정해 주세요.", isRealOcr: false };
  }
  if (status === "unavailable") {
    return { label: "OCR 엔진 미설치 — 직접 입력해 주세요", tone: "coral",
      honest: "선택한 OCR 엔진이 설치/설정되어 있지 않아요. 읽은 척하지 않았어요.", isRealOcr: false };
  }
  return { label: "OCR 실패 — 직접 입력해 주세요", tone: "coral",
    honest: "OCR 호출이 실패해 글자를 읽지 못했어요. 규칙 결과로 대신 채우지 않았어요.", isRealOcr: false };
}

export function qualitySummary(q?: OcrQuality | null): string[] {
  if (!q) return [];
  const out = [...(q.warnings ?? [])];
  if (q.exif_rotated) out.unshift("사진 방향(EXIF)을 바로잡았어요");
  if (q.resized && q.processed_size?.length) out.push(`사진을 ${q.processed_size[0]}×${q.processed_size[1]}로 줄였어요`);
  return out;
}

export function percentBox(bbox: number[] | null | undefined, width?: number | null, height?: number | null) {
  if (!bbox || bbox.length !== 4 || !width || !height) return null;
  return { left: `${(bbox[0] / width) * 100}%`, top: `${(bbox[1] / height) * 100}%`,
    width: `${Math.max(((bbox[2] - bbox[0]) / width) * 100, 0.5)}%`, height: `${Math.max(((bbox[3] - bbox[1]) / height) * 100, 0.5)}%` };
}

export function evidenceForPath(path: string | undefined, evidence?: FieldEvidence[] | null): FieldEvidence | null {
  if (!path || !evidence) return null;
  return evidence.find((e) => e.field === path) ?? null;
}

/** 원문 페이지 텍스트를 활성 필드의 문자 범위로 잘라 앞·강조·뒤로 나눈다. */
export function splitHighlight(text: string, start: number | null | undefined, end: number | null | undefined) {
  if (start == null || end == null || start < 0 || end <= start || end > text.length) return { before: text, hit: "", after: "" };
  return { before: text.slice(0, start), hit: text.slice(start, end), after: text.slice(end) };
}
