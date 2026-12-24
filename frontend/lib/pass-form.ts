// A2 이용권 등록·수정 폼 도우미. 화면 값(문자열) ↔ 서버 입력(PassCreate · PassPatch · intake confirm 중첩 모양).
// 모르는 금액·횟수는 비워 둬요(서버도 추측해서 채우지 않아요).
import type { PassDraft } from "./api.ts";
import type { Pass, PaymentMethod } from "./types.ts";

export type PassForm = { name: string; branch: string; product: string; sessions: string; price: string; signedOn: string; expiresOn: string;
  method: PaymentMethod | ""; amount: string; paidOn: string; months: string; paidCount: string; nextBilling: string; used: string };

export const METHODS: { value: PaymentMethod; label: string }[] = [
  { value: "card_installment", label: "카드 할부" }, { value: "card_lump_sum", label: "카드 일시불" },
  { value: "bank_transfer", label: "계좌이체·체크" }, { value: "cash", label: "현금" },
];

const FIELD_LABEL: { [path: string]: string } = {
  "business.name": "업체 이름", "contract.product_name": "상품 이름", "contract.total_sessions": "총 횟수", "contract.price": "계약 금액",
  "contract.signed_on": "계약일", "payment.method": "결제 방식", "payment.amount": "결제 금액", "payment.paid_on": "결제일",
};
export const fieldLabel = (path: string) => FIELD_LABEL[path] ?? path;
const FIELD_KEY: { [path: string]: keyof PassForm } = {
  "business.name": "name", "contract.product_name": "product", "contract.total_sessions": "sessions", "contract.price": "price",
  "contract.signed_on": "signedOn", "payment.method": "method", "payment.amount": "amount", "payment.paid_on": "paidOn",
};
/** intake missing_fields("contract.price" …) → 폼 칸 이름 */
export const missingKeys = (paths: string[]) => paths.map((p) => FIELD_KEY[p]).filter((k): k is keyof PassForm => !!k);

export const emptyForm = (): PassForm => ({ name: "", branch: "", product: "", sessions: "", price: "", signedOn: "", expiresOn: "", method: "", amount: "", paidOn: "", months: "", paidCount: "", nextBilling: "", used: "" });

const str = (v: unknown) => v == null ? "" : String(v);
/** 칸의 글 → 숫자. "2.5"·"-2"·"두 번"처럼 정수가 아니면 null이에요 (부호·소수점만 지워 다른 값으로 저장하지 않아요). */
const num = (s: string): number | null => { const d = s.normalize("NFKC").replace(/[,\s]/g, "").replace(/(회|번|개월|원)$/, ""); return /^\d+$/.test(d) ? Number(d) : null; };
const notNumber = (s: string) => !!s.trim() && num(s) == null;
const DIGITS_ONLY = "0 이상의 숫자로만 적어 주세요. 예: 5";

export function fromDraft(d: PassDraft): PassForm {
  const inst = d.payment?.installment;
  return { name: str(d.business?.name), branch: str(d.business?.branch), product: str(d.contract?.product_name), sessions: str(d.contract?.total_sessions),
    price: str(d.contract?.price), signedOn: str(d.contract?.signed_on), expiresOn: str(d.contract?.expires_on), method: d.payment?.method ?? "",
    amount: str(d.payment?.amount), paidOn: str(d.payment?.paid_on), months: str(inst?.months), paidCount: str(inst?.paid_count),
    nextBilling: str(inst?.next_billing_on), used: str(d.usage?.used_sessions) };
}

export const fromPass = (p: Pass): PassForm => fromDraft(p as PassDraft);

export function formErrors(f: PassForm): { [key in keyof PassForm]?: string } {
  const e: { [key in keyof PassForm]?: string } = {};
  if (!f.name.trim()) e.name = "업체 이름을 적어 주세요.";
  if (!f.product.trim()) e.product = "상품 이름을 적어 주세요.";
  if (!f.signedOn) e.signedOn = "계약일을 골라 주세요.";
  if (!f.method) e.method = "결제 방식을 골라 주세요.";
  if (num(f.amount) == null) e.amount = "결제 금액을 적어 주세요.";
  if (!f.paidOn) e.paidOn = "결제일을 골라 주세요.";
  const sessions = num(f.sessions), used = num(f.used);
  if (notNumber(f.sessions)) e.sessions = DIGITS_ONLY; else if (sessions === 0) e.sessions = "총 횟수는 1회 이상이에요.";
  if (notNumber(f.used)) e.used = DIGITS_ONLY;
  if (sessions != null && used != null && used > sessions) e.used = "쓴 횟수가 총 횟수보다 많아요.";
  if (f.expiresOn && f.signedOn && f.expiresOn < f.signedOn) e.expiresOn = "만료일이 계약일보다 빨라요.";
  if (f.method === "card_installment") {
    const months = num(f.months), paid = num(f.paidCount) ?? 0;
    if (notNumber(f.paidCount)) e.paidCount = DIGITS_ONLY;
    if (months == null || months < 2) e.months = "할부 개월 수는 2개월 이상이에요.";
    else if (paid > months) e.paidCount = "낸 회차가 할부 개월 수보다 많아요.";
    else if (paid === months && f.nextBilling) e.nextBilling = "다 냈다면 다음 청구일을 비워 주세요.";
  }
  return e;
}

/** 서버로 보낼 중첩 모양. 비운 선택 항목은 null로 보내 지난 값을 지워요. */
export function toPayload(f: PassForm): PassDraft {
  const inst = f.method === "card_installment"
    ? { months: num(f.months) ?? 0, paid_count: num(f.paidCount) ?? 0, next_billing_on: f.nextBilling || null } : null;
  return {
    business: { name: f.name.trim(), branch: f.branch.trim() || null },
    contract: { product_name: f.product.trim(), total_sessions: num(f.sessions), price: num(f.price), signed_on: f.signedOn, expires_on: f.expiresOn || null },
    payment: { method: f.method || undefined, amount: num(f.amount) ?? 0, paid_on: f.paidOn, installment: inst },
    usage: { used_sessions: num(f.used) ?? 0 },
  };
}
