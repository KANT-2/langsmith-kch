"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { request } from "@/lib/api";

type Preview = { found: boolean; amount: number | null; amount_quote: string | null;
  due_on: string | null; due_quote: string | null; partial: boolean };
type Context = {
  amount_scope: "total" | "partial" | "unknown";
  agreed_total: number | null;
  due_on: string | null;
  payment_status: "received" | "not_received" | "unknown";
  request_status: "requested" | "not_requested" | "unknown";
};

export function RefundConversation({ caseId }: { caseId: string }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [date, setDate] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [step, setStep] = useState(0);
  const [scope, setScope] = useState<Context["amount_scope"]>("unknown");
  const [total, setTotal] = useState("");
  const [due, setDue] = useState("");
  const [payment, setPayment] = useState<Context["payment_status"]>("unknown");
  const [requested, setRequested] = useState<Context["request_status"]>("unknown");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = `/api/cases/${encodeURIComponent(caseId)}/refund-conversation`;
  const context: Context = { amount_scope: scope, agreed_total: total ? Number(total) : null,
    due_on: due || null, payment_status: payment, request_status: requested };
  async function find() {
    setBusy(true); setError(""); setPreview(null);
    try {
      setPreview(await request<Preview>(path + "/preview", {
        method: "POST", body: JSON.stringify({ text, message_date: date }) }));
      setStep(1); setScope("unknown"); setTotal(""); setDue("");
      setPayment("unknown"); setRequested("unknown");
    } catch { setError("내용을 확인하지 못했어요. 사건과 연결 상태를 확인해 주세요."); }
    finally { setBusy(false); }
  }
  async function save() {
    if (busy) return;
    setBusy(true); setError("");
    try {
      const result = await request<{ refund: { refund: { refund_id: string } } }>(path, {
        method: "POST", body: JSON.stringify({ text, message_date: date, context }) });
      router.push(`/refunds/${encodeURIComponent(result.refund.refund.refund_id)}`);
    } catch { setError("후보를 저장하지 못했어요. 이미 추적 중인 환불이 있는지 확인해 주세요."); }
    finally { setBusy(false); }
  }
  const back = <button type="button" className="sj-btn sj-btn--text" onClick={() => setStep(step - 1)}>이전 질문</button>;
  return <section className="product-section" aria-label="환불 대화 확인">
    <h2>환불에 대해 어떤 이야기를 들으셨나요?</h2>
    <p>업체 답변이나 들은 내용을 적어 주세요. 모르는 내용은 그대로 두셔도 돼요.</p>
    <label htmlFor="refund-conversation">대화 내용</label>
    <textarea id="refund-conversation" value={text} maxLength={5000} rows={4}
      onChange={(e) => { setText(e.target.value); setPreview(null); setStep(0); }} />
    <label htmlFor="refund-message-date">이 이야기를 들은 날짜</label>
    <input id="refund-message-date" type="date" value={date}
      onChange={(e) => { setDate(e.target.value); setPreview(null); setStep(0); }} />
    <div className="product-actions"><button type="button" className="sj-btn"
      disabled={busy || !text.trim() || !date} onClick={find}>이야기 나누기</button></div>
    {error && <p role="alert">{error}</p>}
    {preview && step > 0 && <div>
      <p role="status">찾은 내용 · 금액 {preview.amount_quote ?? "확인 필요"} · 날짜 {preview.due_quote ?? "확인 필요"}</p>
      {!preview.found && <p>금액이나 날짜가 명확하지 않아요. 함께 확인해 볼게요.</p>}
      {step === 1 && <fieldset><legend>말씀하신 금액은 전체 환불액인가요?</legend>
        <label><input type="radio" name="scope" checked={scope === "total"} onChange={() => setScope("total")} /> 전체예요</label>
        <label><input type="radio" name="scope" checked={scope === "partial"} onChange={() => setScope("partial")} /> 일부예요</label>
        <label><input type="radio" name="scope" checked={scope === "unknown"} onChange={() => setScope("unknown")} /> 잘 모르겠어요</label>
        <button type="button" className="sj-btn" onClick={() => setStep(2)}>다음</button>
      </fieldset>}
      {step === 2 && <div><label htmlFor="refund-total">전체 환불하기로 한 금액을 알고 계신가요?</label>
        <input id="refund-total" type="number" min="1" step="1" value={total} placeholder="모르면 비워 두세요"
          onChange={(e) => setTotal(e.target.value)} />
        <p>일부 지급액과 전체 약속액을 따로 확인해요.</p>{back}
        <button type="button" className="sj-btn" disabled={!!total && (!Number.isSafeInteger(Number(total)) || Number(total) < 1)} onClick={() => setStep(3)}>다음</button>
      </div>}
      {step === 3 && <div><label htmlFor="refund-due">전체 환불금은 언제까지 받기로 하셨나요?</label>
        <input id="refund-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
        <p>아직 정해지지 않았다면 비워 두세요.</p>{back}
        <button type="button" className="sj-btn" onClick={() => setStep(4)}>다음</button>
      </div>}
      {step === 4 && <fieldset><legend>이미 받은 돈이 있나요?</legend>
        <label><input type="radio" name="payment" checked={payment === "received"} onChange={() => setPayment("received")} /> 받았어요</label>
        <label><input type="radio" name="payment" checked={payment === "not_received"} onChange={() => setPayment("not_received")} /> 아직 못 받았어요</label>
        <label><input type="radio" name="payment" checked={payment === "unknown"} onChange={() => setPayment("unknown")} /> 확인이 필요해요</label>
        <p>입금액은 증빙을 확인한 뒤 별도로 반영해요.</p>{back}
        <button type="button" className="sj-btn" onClick={() => setStep(5)}>다음</button>
      </fieldset>}
      {step === 5 && <fieldset><legend>업체에 직접 환불을 요청하셨나요?</legend>
        <label><input type="radio" name="requested" checked={requested === "requested"} onChange={() => setRequested("requested")} /> 요청했어요</label>
        <label><input type="radio" name="requested" checked={requested === "not_requested"} onChange={() => setRequested("not_requested")} /> 아직이에요</label>
        <label><input type="radio" name="requested" checked={requested === "unknown"} onChange={() => setRequested("unknown")} /> 확인이 필요해요</label>
        {back}<button type="button" className="sj-btn" onClick={() => setStep(6)}>확인 내용 보기</button>
      </fieldset>}
      {step === 6 && <div>
        <h3>함께 확인한 내용</h3>
        <p>금액 범위 · {scope === "total" ? "전체" : scope === "partial" ? "일부" : "모름"}</p>
        <p>전체 약속액 · {total ? Number(total).toLocaleString("ko-KR") + "원" : "확인 필요"}</p>
        <p>전체 지급일 · {due || "확인 필요"}</p>
        <p>입금 여부 · {payment === "received" ? "받음" : payment === "not_received" ? "받지 않음" : "확인 필요"}</p>
        <p>요청 여부 · {requested === "requested" ? "요청함" : requested === "not_requested" ? "요청 전" : "확인 필요"}</p>
        <p>이용권 계약의 환급 조건과 업체 답변을 함께 확인해요. 아래 자료는 일반 참고자료이며 이 사건에 자동 적용되지는 않아요.</p>
        <ul>
          <li><a href="https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=290239&efYd=20261002" target="_blank" rel="noreferrer">방문판매법 · 계속거래와 해지</a></li>
          <li><a href="https://www.korea.kr/briefing/pressReleaseView.do?newsId=156771362" target="_blank" rel="noreferrer">공정위 요가·필라테스 표준약관</a></li>
        </ul>
        <p>입금은 증빙 확인 전까지 합산하지 않아요. 다음 화면에서 실제 요청 여부와 약속 조건을 다시 확인하면 등록할 수 있어요.</p>
        {back}<button type="button" className="sj-btn" disabled={busy} onClick={save}>검토할 후보로 저장</button>
      </div>}
    </div>}
  </section>;
}
