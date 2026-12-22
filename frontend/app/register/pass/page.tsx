"use client";
// A2-3 이용권 직접 입력 → DONE. POST /api/passes (서버가 pass_id·사용 횟수 기본값을 만들어요).
import { useSearchParams } from "next/navigation";
import { Suspense, useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { PassFields, RegisterDone } from "@/components/td/pass-form";
import { Lead } from "@/components/td/flow";
import { PrepayChecklist, PrepayReview } from "@/components/prepay-checklist";
import { ApiError, errorMessage, wave } from "@/lib/api";
import { emptyForm, formErrors, toPayload } from "@/lib/pass-form";
import type { Pass } from "@/lib/types";

export default function Page() { return <Suspense><NewPass /></Suspense>; }

function NewPass() {
  const before = useSearchParams().get("before") === "1";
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
  if (before) return <ProductShell current="/passes" back="/register" title="계약 전 확인">
    <Lead face="E13" title="결제하기 전에 물어보세요.">계약이 좋은지 나쁜지는 판단하지 않아요. 나중에 문제가 될 만한 질문만 챙겨요.</Lead>
    <PrepayReview onNext={() => { window.history.pushState(null, "", "/register/pass"); window.scrollTo(0, 0); }} />
  </ProductShell>;
  return <ProductShell current="/passes" back="/register" title="이용권 직접 입력"
    cta={<button type="button" className="btn pri" disabled={busy} onClick={save}>{busy ? "저장하고 있어요…" : "이용권 저장하기"}</button>}>
    <Lead title="결제한 이용권을 적어 주세요.">적어 주신 그대로만 기억해요. 카드 번호와 계좌 번호는 필요 없어요.</Lead>
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    {show && Object.keys(errors).length > 0 && <p className="help err mt-12" role="alert">빨갛게 표시한 칸을 채워 주세요.</p>}
    <PassFields f={f} set={setF} errors={errors} show={show} disabled={busy} />
    <div className="folds"><PrepayChecklist price={Number(f.price.replace(/\D/g, "")) || undefined} /></div>
  </ProductShell>;
}
