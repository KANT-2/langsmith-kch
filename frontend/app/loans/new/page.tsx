"use client";
// LOAN 빌려준 돈 등록 (v1.5 · 직접 입력). POST /api/loans. 상대 이름 대신 별칭만 적어요(실명·연락처 저장 안 함).
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { Lead } from "@/components/td/flow";
import { errorMessage, v15 } from "@/lib/api";
import { takeTalk } from "@/lib/talk";
import { AmountField, DateField } from "@/components/ui/fields";

type Interest = "none_explicit" | "agreed" | "unknown";
const INTEREST_CHOICES: [Interest, string][] = [["none_explicit", "안 받기로 했어요"], ["agreed", "받기로 했어요"], ["unknown", "아직 몰라요"]];
const WHERE = ["카톡·문자", "차용증", "말로"];
const MAX_RATE = 20; // 이자제한법 최고이자율 (서버 InterestTerms도 20 이하만 받아요)

export default function NewLoan() {
  const router = useRouter();
  const [who, setWho] = useState("");
  const [amount, setAmount] = useState("");
  const [due, setDue] = useState("");
  // 이자: 고르기 전에는 아무것도 가정하지 않아요. 안 받기·받기는 어디서 약속했는지 함께 받아요.
  const [interest, setInterest] = useState<Interest | null>(null);
  const [where, setWhere] = useState("");
  const [detail, setDetail] = useState("");
  const [rate, setRate] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [heard, setHeard] = useState<string[] | null>(null);
  const lock = useRef(false);
  // 말로 등록하기에서 넘어온 값. 한 번만 채우고, 저장은 아래 버튼으로 직접 해요.
  useEffect(() => { const t = setTimeout(() => { const r = takeTalk("loan"); if (!r) return; setWho(r.loan.who); setAmount(r.loan.amount); setDue(r.loan.due); setInterest(r.loan.interest === "none_explicit" ? "none_explicit" : null); setHeard(r.found); }, 0); return () => clearTimeout(t); }, []);
  const won = Number(amount.replace(/\D/g, "")) || 0;
  const pct = Number(rate.replace(/[^\d.]/g, ""));
  const rateError = interest === "agreed" && rate.trim() && !(pct > 0 && pct <= MAX_RATE)
    ? pct > MAX_RATE ? `법으로 받을 수 있는 이자는 1년에 ${MAX_RATE}%까지예요. 넘는 부분은 받을 수 없어요.` : "0보다 큰 숫자로 적어 주세요."
    : "";
  const basis = [where, detail.trim()].filter(Boolean).join(" · ");
  const interestOk = interest === "unknown" || (interest === "none_explicit" && where) || (interest === "agreed" && where && rate.trim() && !rateError);
  const ok = who.trim() && won > 0 && due && interestOk;
  async function save() {
    if (lock.current || !ok) return;
    lock.current = true; setBusy(true); setError("");
    try {
      const r = await v15.createLoan({ counterparty_ref: who.trim(), principal: won, due_on: due, interest_kind: interest!, ...(interest !== "unknown" ? { interest_basis: basis } : {}), ...(interest === "agreed" ? { annual_rate_pct: pct } : {}), funded: true });
      router.push(`/loans/${encodeURIComponent(r.loan.loan_id)}`);
    } catch (e) { setError(errorMessage(e)); lock.current = false; setBusy(false); }
  }
  return <ProductShell current="/passes" back="/register" title="빌려준 돈 등록"
    cta={<button type="button" className="btn pri" disabled={busy || !ok} onClick={save}>{busy ? "저장하고 있어요…" : "약속 저장하기"}</button>}>
    <Lead title="둘이 정한 약속을 적어 주세요.">돈은 옮기지 않고, 적어 주신 약속만 챙겨요.</Lead>
    {heard && <div className="guard mt-8" role="status"><div><b>{heard.length ? `${heard.join(", ")} 칸을 채워 뒀어요.` : "말에서 찾은 값이 없어요."}</b> 맞는지 보고 빈칸을 채워 주세요. 아직 저장하지 않았어요.</div></div>}
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <section className="loan-part"><h2 className="lbl-s">상대와 금액</h2>
    <div className="field mt-16"><label htmlFor="who">누구에게 빌려줬나요?</label><input id="who" className="inp" maxLength={40} placeholder="예: 동기, 회사 선배" value={who} onChange={(e) => setWho(e.target.value)} />
      <p className="help">실명·연락처 대신 알아볼 수 있는 별칭만 적어 주세요.</p></div>
    <AmountField id="amt" className="mt-12" label="빌려준 금액" placeholder="예: 1,000,000" value={amount} onChange={setAmount} />
    </section>
    <section className="loan-part"><h2 className="lbl-s">상환 약속</h2>
    <DateField id="due" className="mt-12" label="갚기로 한 날" value={due} onChange={setDue} min="2000-01-01" help="이미 지난 날도 적을 수 있어요." />
    <div className="field mt-12"><label id="interest-q">이자는 어떻게 하기로 했나요?</label><div className="seg" role="group" aria-labelledby="interest-q">
      {INTEREST_CHOICES.map(([k, label]) => <button key={k} type="button" aria-pressed={interest === k} onClick={() => setInterest(k)}>{label}</button>)}</div>
      {interest === "unknown" && <p className="help">정하면 나중에 바꿀 수 있어요. 그동안 이자는 계산하지 않아요.</p>}</div>
    {interest === "agreed" && <div className="field mt-12"><label htmlFor="rate">1년에 몇 %예요?</label>
      <input id="rate" className="inp" inputMode="decimal" maxLength={5} placeholder="예: 5 (%)" value={rate} aria-invalid={!!rateError} aria-describedby="rate-help" onChange={(e) => setRate(e.target.value)} />
      <p id="rate-help" className={rateError ? "td-err" : "help"} role={rateError ? "alert" : undefined}>{rateError || `한 달에 몇 %로 정했다면 12를 곱해 적어 주세요. 최대 ${MAX_RATE}%예요.`}</p></div>}
    {(interest === "none_explicit" || interest === "agreed") && <div className="field mt-12"><label id="where-q">어디서 약속했나요?</label>
      <div className="seg" role="group" aria-labelledby="where-q">{WHERE.map((w) => <button key={w} type="button" aria-pressed={where === w} onClick={() => setWhere(w)}>{w}</button>)}</div>
      <input aria-label="약속한 날이나 내용 (선택)" className="inp mt-8" maxLength={150} placeholder="언제 약속했는지 적어 두면 좋아요 (선택)" value={detail} onChange={(e) => setDetail(e.target.value)} /></div>}
    </section>
  </ProductShell>;
}
