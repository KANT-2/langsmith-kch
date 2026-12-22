"use client";
// LOAN 빌려준 돈 등록 (v1.5 · 직접 입력). POST /api/loans. 상대 이름 대신 별칭만 적어요(실명·연락처 저장 안 함).
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { Lead } from "@/components/td/flow";
import { errorMessage, v15 } from "@/lib/api";
import { takeTalk } from "@/lib/talk";
import { AmountField, DateField } from "@/components/ui/fields";

export default function NewLoan() {
  const router = useRouter();
  const [who, setWho] = useState("");
  const [amount, setAmount] = useState("");
  const [due, setDue] = useState("");
  const [interest, setInterest] = useState<"none_explicit" | "unknown">("none_explicit");
  const [basis, setBasis] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [heard, setHeard] = useState<string[] | null>(null);
  const lock = useRef(false);
  // 말로 등록하기에서 넘어온 값. 한 번만 채우고, 저장은 아래 버튼으로 직접 해요.
  useEffect(() => { const t = setTimeout(() => { const r = takeTalk("loan"); if (!r) return; setWho(r.loan.who); setAmount(r.loan.amount); setDue(r.loan.due); setInterest(r.loan.interest); setHeard(r.found); }, 0); return () => clearTimeout(t); }, []);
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
    <Lead title="둘이 정한 약속을 적어 주세요.">돈은 옮기지 않고, 적어 주신 약속만 챙겨요.</Lead>
    {heard && <div className="guard mt-8" role="status"><div><b>{heard.length ? `${heard.join(", ")} 칸을 채워 뒀어요.` : "말에서 찾은 값이 없어요."}</b> 맞는지 보고 빈칸을 채워 주세요. 아직 저장하지 않았어요.</div></div>}
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <section className="loan-part"><h2 className="lbl-s">상대와 금액</h2>
    <div className="field mt-16"><label htmlFor="who">누구에게 빌려줬나요?</label><input id="who" className="inp" maxLength={40} placeholder="예: 친구 B" value={who} onChange={(e) => setWho(e.target.value)} />
      <p className="help">실명·연락처 대신 알아볼 수 있는 별칭만 적어 주세요.</p></div>
    <AmountField id="amt" className="mt-12" label="빌려준 금액" placeholder="예: 1,000,000" value={amount} onChange={setAmount} />
    </section>
    <section className="loan-part"><h2 className="lbl-s">상환 약속</h2>
    <DateField id="due" className="mt-12" label="갚기로 한 날" value={due} onChange={setDue} min="2000-01-01" help="이미 지난 날도 적을 수 있어요." />
    <div className="field mt-12"><label>이자</label><div className="seg" role="group" aria-label="이자">
      <button type="button" aria-pressed={interest === "none_explicit"} onClick={() => setInterest("none_explicit")}>무이자로 정함</button>
      <button type="button" aria-pressed={interest === "unknown"} onClick={() => setInterest("unknown")}>정하지 않음</button></div></div>
    {interest === "none_explicit" && <div className="field mt-12"><label htmlFor="basis">무이자로 정한 근거</label><input id="basis" className="inp" maxLength={200} placeholder="예: 차용증, 12월 14일 카톡" value={basis} onChange={(e) => setBasis(e.target.value)} /></div>}
    </section>
  </ProductShell>;
}
