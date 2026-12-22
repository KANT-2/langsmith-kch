"use client";
// A2-3 이용권 직접 입력 → DONE. POST /api/passes (서버가 pass_id·사용 횟수 기본값을 만들어요).
import { useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { PassFields, RegisterDone } from "@/components/td/pass-form";
import { PrepayChecklist } from "@/components/prepay-checklist";
import { Guard, Hdr } from "@/components/td/ui";
import { ApiError, errorMessage, wave } from "@/lib/api";
import { emptyForm, formErrors, toPayload } from "@/lib/pass-form";
import type { Pass } from "@/lib/types";

export default function NewPass() {
  const [f, setF] = useState(emptyForm());
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<Pass | null>(null);
  const lock = useRef(false);
  const errors = formErrors(f);
  async function save() {
    setShow(true);
    if (lock.current || Object.keys(errors).length) return;
    lock.current = true; setBusy(true); setError("");
    try { setDone(await wave.createPass(toPayload(f))); }
    catch (e) {
      const detail = e instanceof ApiError && e.status === 422 && typeof e.data.detail === "string" ? e.data.detail : "";
      setError(detail || errorMessage(e)); lock.current = false; setBusy(false);
    }
  }
  if (done) return <ProductShell current="/passes" back="/passes" title="등록 완료"><RegisterDone passId={done.pass_id} title={`${done.business.name} ${done.contract.product_name}`} /></ProductShell>;
  return <ProductShell current="/passes" back="/register" title="이용권 직접 입력"
    cta={<button type="button" className="btn pri" disabled={busy} onClick={save}>{busy ? "저장하고 있어요…" : "이용권 저장하기"}</button>}>
    <Hdr face="E07" eyebrow="이용권 · 직접 입력" title={<>결제한 이용권을<br />적어 주세요</>} sub="적어 주신 그대로만 기억해요." sm />
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    {show && Object.keys(errors).length > 0 && <p className="help err mt-12" role="alert">빨갛게 표시한 칸을 채워 주세요.</p>}
    <PassFields f={f} set={setF} errors={errors} show={show} disabled={busy} />
    <PrepayChecklist price={Number(f.price.replace(/\D/g, "")) || undefined} />
    <Guard icon="shield">카드 번호·계좌 번호는 적지 않아요. 결제 방식과 금액만 있으면 돼요.</Guard>
  </ProductShell>;
}
