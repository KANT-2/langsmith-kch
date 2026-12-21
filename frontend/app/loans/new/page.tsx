"use client";
// LOAN 빌려준 돈 등록 (v1.5 · 직접 입력). POST /api/loans. 상대 이름 대신 별칭만 적어요(실명·연락처 저장 안 함).
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { Guard, Hdr } from "@/components/td/ui";
import { errorMessage, v15 } from "@/lib/api";

export default function NewLoan() {
  const router = useRouter();
  const [who, setWho] = useState("");
  const [amount, setAmount] = useState("");
  const [due, setDue] = useState("");
  const [interest, setInterest] = useState<"none_explicit" | "unknown">("none_explicit");
  const [basis, setBasis] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const lock = useRef(false);
  const won = Number(amount.replace(/\D/g, "")) || 0;
  const ok = who.trim() && won > 0 && due && (interest === "unknown" || basis.trim());
  async function save() {
    if (lock.current || !ok) return;
    lock.current = true; setBusy(true); setError("");
    try {
      const r = await v15.createLoan({ counterparty_ref: who.trim(), principal: won, due_on: due, interest_kind: interest, ...(interest === "none_explicit" ? { interest_basis: basis.trim() } : {}), funded: true });
      router.push(`/loans/${encodeURIComponent(r.loan.loan_id)}`);
    } catch (e) { setError(errorMessage(e)); lock.current = false; setBusy(false); }
  }
  return <ProductShell current="/passes" back="/register" title="빌려준 돈 등록"
    cta={<button type="button" className="btn pri" disabled={busy || !ok} onClick={save}>{busy ? "저장하고 있어요…" : "약속 저장하기"}</button>}>
    <Hdr face="E07" eyebrow="빌려준 돈 · 직접 입력" title={<>둘이 정한 약속을<br />적어 주세요</>} sub="적어 주신 그대로만 기억해요." sm />
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <div className="field mt-16"><label htmlFor="who">누구에게 빌려줬나요?</label><input id="who" className="inp" maxLength={40} placeholder="예: 친구 B" value={who} onChange={(e) => setWho(e.target.value)} />
      <p className="help">실명·연락처 대신 알아볼 수 있는 별칭만 적어 주세요.</p></div>
    <div className="field mt-12"><label htmlFor="amt">빌려준 금액</label><input id="amt" className="inp num" inputMode="numeric" placeholder="예: 1,000,000" value={amount} onChange={(e) => setAmount(e.target.value)} /></div>
    <div className="field mt-12"><label htmlFor="due">갚기로 한 날</label><input id="due" type="date" className="inp" value={due} onChange={(e) => setDue(e.target.value)} /></div>
    <div className="field mt-12"><label>이자</label><div className="seg" role="group" aria-label="이자">
      <button type="button" aria-pressed={interest === "none_explicit"} onClick={() => setInterest("none_explicit")}>무이자로 정함</button>
      <button type="button" aria-pressed={interest === "unknown"} onClick={() => setInterest("unknown")}>정하지 않음</button></div></div>
    {interest === "none_explicit" && <div className="field mt-12"><label htmlFor="basis">무이자로 정한 근거</label><input id="basis" className="inp" maxLength={200} placeholder="예: 차용증 v1 · 카톡 12/14" value={basis} onChange={(e) => setBasis(e.target.value)} /></div>}
    <Guard icon="edit">서명은 각자 직접 해요. 돈은 옮기지 않고, 적은 약속만 챙겨요.</Guard>
  </ProductShell>;
}
