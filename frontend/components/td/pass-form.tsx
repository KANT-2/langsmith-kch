"use client";
// A2-2·A2-3 이용권 입력 칸 (직접 입력 · 문서 인식 초안 확인 · 수정 공용). 값 검사는 lib/pass-form.ts.
import Link from "next/link";
import type { ReactNode } from "react";
import { METHODS, type PassForm } from "@/lib/pass-form";
import { Hdr } from "./ui";

type Errors = { [key in keyof PassForm]?: string };

export function PassFields({ f, set, errors, show, missing = [], disabled, uncertain = [], notes = {}, onFocusField }: {
  f: PassForm; set: (f: PassForm) => void; errors: Errors; show: boolean;
  missing?: (keyof PassForm)[]; disabled?: boolean; uncertain?: (keyof PassForm)[];
  notes?: { [key in keyof PassForm]?: string }; onFocusField?: (key: keyof PassForm) => void }) {
  const field = (key: keyof PassForm, label: string, input: ReactNode, help?: string) => {
    const err = show ? errors[key] : undefined;
    const needCheck = uncertain.includes(key) && !err;
    const note = needCheck ? (notes[key] || "확인이 필요해요") : "";
    return <div className={`field mt-12 ${needCheck ? "ocr-uncertain" : ""}`} data-field={key}>
      <label htmlFor={`pf-${key}`}>{label}{missing.includes(key) && !f[key] ? " · 문서에서 못 읽었어요" : ""}{needCheck && <span className="ocr-need">확인 필요</span>}</label>{input}
      {err ? <p className="help err" role="alert">{err}</p> : note ? <p className="help ocr-note" role="note">{note}</p> : help ? <p className="help">{help}</p> : null}</div>;
  };
  const cls = (key: keyof PassForm) => `inp ${(show && errors[key]) || (missing.includes(key) && !f[key]) ? "err" : ""} ${uncertain.includes(key) && !(show && errors[key]) ? "uncertain" : ""}`;
  const text = (key: keyof PassForm, ph: string, extra: { inputMode?: "numeric"; type?: string; maxLength?: number } = {}) =>
    <input id={`pf-${key}`} className={`${cls(key)} ${extra.inputMode ? "num" : ""}`} placeholder={ph} value={f[key]} disabled={disabled} {...extra}
      onFocus={() => onFocusField?.(key)} onChange={(e) => { onFocusField?.(key); set({ ...f, [key]: e.target.value }); }} />;
  return <>
    <p className="cap" style={{ fontWeight: 700, margin: "16px 4px 0" }}>업체와 상품</p>
    {field("name", "업체 이름", text("name", "예: B필라테스", { maxLength: 120 }))}
    {field("branch", "지점 (선택)", text("branch", "예: 망원점", { maxLength: 80 }))}
    {field("product", "상품 이름", text("product", "예: 30회 이용권", { maxLength: 120 }))}
    <div className="btn-row">
      {field("sessions", "총 횟수 (선택)", text("sessions", "예: 30", { inputMode: "numeric" }))}
      {field("used", "지금까지 쓴 횟수", text("used", "예: 0", { inputMode: "numeric" }))}
    </div>
    {field("price", "계약 금액 (선택)", text("price", "예: 1,500,000", { inputMode: "numeric" }), "모르면 비워 두세요. 추측해서 채우지 않아요.")}
    <div className="btn-row">
      {field("signedOn", "계약일", text("signedOn", "", { type: "date" }))}
      {field("expiresOn", "만료일 (선택)", text("expiresOn", "", { type: "date" }))}
    </div>
    <p className="cap" style={{ fontWeight: 700, margin: "20px 4px 0" }}>결제</p>
    {field("method", "결제 방식", <div className="seg" role="group" aria-label="결제 방식" id="pf-method">
      {METHODS.map((m) => <button key={m.value} type="button" aria-pressed={f.method === m.value} disabled={disabled} onClick={() => { onFocusField?.("method"); set({ ...f, method: m.value }); }}>{m.label}</button>)}</div>)}
    <div className="btn-row">
      {field("amount", "결제 금액", text("amount", "예: 1,500,000", { inputMode: "numeric" }))}
      {field("paidOn", "결제일", text("paidOn", "", { type: "date" }))}
    </div>
    {f.method === "card_installment" && <>
      <div className="btn-row">
        {field("months", "할부 개월 수", text("months", "예: 6", { inputMode: "numeric" }))}
        {field("paidCount", "지금까지 낸 회차", text("paidCount", "예: 2", { inputMode: "numeric" }))}
      </div>
      {field("nextBilling", "다음 청구일 (선택)", text("nextBilling", "", { type: "date" }), "카드 할부 항변 안내에 써요.")}
    </>}
  </>;
}

export function RegisterDone({ passId, title }: { passId: string; title: string }) {
  return <>
    <Hdr face="E22" eyebrow="등록 완료 · AI 관리 시작" title={<>{title}<br />이제 떼돈이 챙길게요</>} sub="AI 관리가 시작됐어요. 기한과 소식은 제가 지켜보고, 알릴 일이 생기면 알림함에 모아 둘게요." />
    <Link className="btn pri mt-20" href={`/passes/${encodeURIComponent(passId)}`}>등록한 이용권 보기 (AI 관리 현황)</Link>
    <Link className="btn sec mt-12" href="/register">다른 약속 더 등록하기</Link>
  </>;
}
