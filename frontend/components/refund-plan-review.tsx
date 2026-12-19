"use client";
import { useState } from "react";
import { request } from "@/lib/api";
import { todayIso } from "@/lib/refunds";

type Result = {
  decision: string; warnings: string[]; installment_sum: number | null;
  offered_difference: number | null;
  citations: { id: string; title: string; url: string; quote: string; condition: string;
    effective_from: string; checked_through: string }[];
  consumer_agency: { title: string; url: string; note: string };
  cases: { id: string; title: string; url: string; summary: string; condition: string }[];
};

export function RefundPlanReview({ refundId, termsVersion, currentAmount, hasLinked, onChanged }: {
  refundId: string; termsVersion: number; currentAmount: number | null; hasLinked: boolean; onChanged: () => void;
}) {
  const [question, setQuestion] = useState("");
  const [asOf, setAsOf] = useState(todayIso());
  const [original, setOriginal] = useState("");
  const [offered, setOffered] = useState("");
  const [parts, setParts] = useState("");
  const [dates, setDates] = useState("");
  const [cash, setCash] = useState("");
  const [noncash, setNoncash] = useState("");
  const [acceptance, setAcceptance] = useState("unknown");
  const [noncashReceived, setNoncashReceived] = useState("unknown");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmSave, setConfirmSave] = useState(false);
  const [allowUnlink, setAllowUnlink] = useState(false);
  async function review() {
    const values = parts.trim() ? parts.split(",").map((x) => Number(x.trim())) : [];
    const optional = [original, offered, cash, noncash].filter(Boolean).map(Number);
    if ([...values, ...optional].some((x) => !Number.isSafeInteger(x) || x < 0)) {
      setError("금액은 원 단위 숫자로 입력해 주세요."); return;
    }
    setBusy(true); setError(""); setResult(null); setConfirmSave(false); setAllowUnlink(false);
    try {
      setResult(await request<Result>(`/api/refunds/${encodeURIComponent(refundId)}/payment-plan-review`, {
        method: "POST", body: JSON.stringify({
          question, as_of: asOf, original_amount: original ? Number(original) : null,
          offered_total: offered ? Number(offered) : null, installments: values,
          installment_dates: dates.trim() ? dates.split(",").map((x) => x.trim()) : [],
          cash_amount: cash ? Number(cash) : null, noncash_value: noncash ? Number(noncash) : null,
          acceptance, noncash_received: noncashReceived,
        }),
      }));
    } catch { setError("제안을 확인하지 못했어요. 입력과 연결 상태를 확인해 주세요."); }
    finally { setBusy(false); }
  }
  async function saveSchedule() {
    const values = parts.split(",").map((x) => Number(x.trim()));
    const days = dates.split(",").map((x) => x.trim());
    if (original && Number(original) !== currentAmount) {
      setError("입력한 기존 환불액이 현재 기록과 달라요. 먼저 기존 약속을 확인해 주세요.");
      return;
    }
    if (!confirmSave || (hasLinked && !allowUnlink) || acceptance !== "accepted" || !offered || values.length !== days.length ||
        values.some((x) => !Number.isSafeInteger(x) || x <= 0) ||
        values.reduce((a, b) => a + b, 0) !== Number(offered) ||
        days.some((x) => !/^\d{4}-\d{2}-\d{2}$/.test(x)) || Number(noncash || 0) > 0) {
      setError("수락 여부와 전체 금액, 각 회차 금액·날짜를 확인해 주세요. 다른 방식이 섞인 일정은 아직 저장할 수 없어요.");
      return;
    }
    setBusy(true); setError("");
    try {
      await request(`/api/refunds/${encodeURIComponent(refundId)}/schedule`, {
        method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ expected_terms_version: termsVersion,
          agreed_total: Number(offered), confirmed_by_user: true, allow_unlink_allocations: allowUnlink,
          expected_original_amount: original ? Number(original) : null,
          installments: values.map((amount, i) => ({ installment_id: crypto.randomUUID(), amount, due_on: days[i] })) }),
      });
      setConfirmSave(false); setResult(null); onChanged();
    } catch { setError("일정을 저장하지 못했어요. 기존 약속과 회차 금액을 다시 확인해 주세요."); }
    finally { setBusy(false); }
  }
  return <details className="product-section">
    <summary>나눠 받거나 다른 방식으로 받는 제안을 살펴볼게요</summary>
    <p>제안과 기존 환불 약속은 별도로 살펴봐요. 빈칸은 모르는 상태로 남겨 둡니다.</p>
    <label htmlFor="plan-question">업체가 어떤 제안을 했나요?</label>
    <textarea id="plan-question" rows={3} value={question} maxLength={1000}
      onChange={(e) => { setQuestion(e.target.value); setResult(null); }} />
    <label htmlFor="plan-asof">확인할 기준일</label>
    <input id="plan-asof" type="date" value={asOf} onChange={(e) => { setAsOf(e.target.value); setResult(null); }} />
    <label htmlFor="plan-original">기존 환불액 · 원</label>
    <input id="plan-original" type="number" min="1" value={original} onChange={(e) => { setOriginal(e.target.value); setResult(null); }} />
    <label htmlFor="plan-offered">새로 제안한 총액 · 원</label>
    <input id="plan-offered" type="number" min="1" value={offered} onChange={(e) => { setOffered(e.target.value); setResult(null); }} />
    <label htmlFor="plan-parts">각 회차 금액 · 쉼표로 구분</label>
    <input id="plan-parts" value={parts} placeholder="330000,330000,330000" onChange={(e) => { setParts(e.target.value); setResult(null); }} />
    <label htmlFor="plan-dates">회차별 지급일 · 연-월-일을 쉼표로 구분</label>
    <input id="plan-dates" value={dates} placeholder="2026-12-31,2027-01-31,2027-02-28"
      onChange={(e) => { setDates(e.target.value); setResult(null); }} />
    <label htmlFor="plan-cash">현금으로 제안한 금액 · 원</label>
    <input id="plan-cash" type="number" min="0" value={cash} onChange={(e) => { setCash(e.target.value); setResult(null); }} />
    <label htmlFor="plan-noncash">다른 방식으로 제안한 가치 · 원</label>
    <input id="plan-noncash" type="number" min="0" value={noncash} onChange={(e) => { setNoncash(e.target.value); setResult(null); }} />
    <label htmlFor="plan-acceptance">이 제안을 수락하셨나요?</label>
    <select id="plan-acceptance" value={acceptance} onChange={(e) => { setAcceptance(e.target.value); setResult(null); }}>
      <option value="unknown">아직 확인이 필요해요</option><option value="accepted">수락했어요</option><option value="rejected">수락하지 않았어요</option>
    </select>
    <label htmlFor="plan-received">다른 방식의 물건이나 이용권을 실제로 받으셨나요?</label>
    <select id="plan-received" value={noncashReceived} onChange={(e) => { setNoncashReceived(e.target.value); setResult(null); }}>
      <option value="unknown">확인이 필요해요</option><option value="received">받았어요</option><option value="not_received">아직 못 받았어요</option>
    </select>
    <p>금액과 날짜만 확인하며, 이 화면에서 제안을 수락하거나 받은 금액으로 기록하지 않아요.</p>
    <button type="button" className="sj-btn" disabled={busy || !question.trim() || !asOf}
      onClick={review}>제안과 근거 살펴보기</button>
    {error && <p role="alert">{error}</p>}
    {result && <div role="status">
      {result.installment_sum != null && <p>입력한 회차 합계 · {result.installment_sum.toLocaleString("ko-KR")}원</p>}
      {result.offered_difference != null && <p>새 제안과 기존 환불액의 차이 · {result.offered_difference.toLocaleString("ko-KR")}원. 이 차이의 법적 성격은 별도 확인이 필요해요.</p>}
      {result.warnings.map((w) => <p key={w}>{w}</p>)}
      <p>아래는 확인할 근거 후보예요. 계약과 사건에 실제 적용되는지는 별도 확인이 필요해요.</p>
      {result.citations.map((c) => <article key={c.id}>
        <h3><a href={c.url} target="_blank" rel="noreferrer">{c.title}</a></h3>
        <p>{c.quote}</p><p>{c.condition}</p>
        <small>시행 {c.effective_from} · 원문 확인 {c.checked_through}</small>
      </article>)}
      <p><a href={result.consumer_agency.url} target="_blank" rel="noreferrer">{result.consumer_agency.title}</a> · {result.consumer_agency.note}</p>
      {result.cases.map((c) => <article key={c.id}><h3><a href={c.url} target="_blank" rel="noreferrer">{c.title}</a></h3>
        <p>{c.summary} {c.condition}</p><p>다른 사건의 사례이며, 동일한 결과를 보장하지 않아요.</p></article>)}
      <p>현재 기록된 약속액 {currentAmount == null ? "확인 필요" : currentAmount.toLocaleString("ko-KR") + "원"}을
        새 전체 약속액으로 바꾸고, 이전 금액은 이력에 남겨요.</p>
      <label><input type="checkbox" checked={confirmSave} onChange={(e) => setConfirmSave(e.target.checked)} />
        업체와 합의한 전체 금액과 회차별 지급일을 확인했어요.</label>
      {hasLinked && <label><input type="checkbox" checked={allowUnlink} onChange={(e) => setAllowUnlink(e.target.checked)} />
        이전 회차 연결을 해제하고 새 일정에 다시 연결할게요. 기존 수령 기록은 유지돼요.</label>}
      <button type="button" className="sj-btn" disabled={busy || !confirmSave || (hasLinked && !allowUnlink) || acceptance !== "accepted"}
        onClick={saveSchedule}>합의한 회차 일정 저장</button>
    </div>}
  </details>;
}
