"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { request } from "@/lib/api";

type Preview = { found: boolean; amount: number | null; amount_quote: string | null;
  due_on: string | null; due_quote: string | null; partial: boolean };

export function RefundConversation({ caseId }: { caseId: string }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [date, setDate] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = `/api/cases/${encodeURIComponent(caseId)}/refund-conversation`;
  const data = () => JSON.stringify({ text, message_date: date });
  async function find() {
    setBusy(true); setError(""); setPreview(null);
    try {
      setPreview(await request<Preview>(path + "/preview", { method: "POST", body: data() }));
    } catch { setError("내용을 확인하지 못했어요. 사건과 연결 상태를 확인해 주세요."); }
    finally { setBusy(false); }
  }
  async function save() {
    if (!preview?.found || busy) return;
    setBusy(true); setError("");
    try {
      const result = await request<{ refund: { refund: { refund_id: string } } }>(
        path, { method: "POST", body: data() });
      router.push(`/refunds/${encodeURIComponent(result.refund.refund.refund_id)}`);
    } catch { setError("후보를 저장하지 못했어요. 이미 추적 중인 환불이 있는지 확인해 주세요."); }
    finally { setBusy(false); }
  }
  return <section className="product-section" aria-label="환불 대화 확인">
    <h2>환불에 대해 어떤 이야기를 들으셨나요?</h2>
    <p>업체 답변이나 들은 내용을 적어 주세요. 먼저 후보를 보여 드리고, 확인하기 전에는 약속을 등록하지 않아요.</p>
    <label htmlFor="refund-conversation">대화 내용</label>
    <textarea id="refund-conversation" value={text} maxLength={5000} rows={4}
      onChange={(e) => { setText(e.target.value); setPreview(null); }} />
    <label htmlFor="refund-message-date">이 이야기를 들은 날짜</label>
    <input id="refund-message-date" type="date" value={date}
      onChange={(e) => { setDate(e.target.value); setPreview(null); }} />
    <div className="product-actions"><button type="button" className="sj-btn"
      disabled={busy || !text.trim() || !date} onClick={find}>환불 내용 찾아보기</button></div>
    {error && <p role="alert">{error}</p>}
    {preview && <div role="status">
      {!preview.found ? <p>금액이나 날짜를 찾지 못했어요. 업체의 답변을 더 자세히 적어 주세요.</p> : <>
        <p>찾은 금액 · {preview.amount_quote ?? "확인 필요"}
          {preview.amount != null && ` (${preview.amount.toLocaleString("ko-KR")}원)`}</p>
        <p>찾은 날짜 · {preview.due_quote ?? "확인 필요"}
          {preview.due_on && ` (${preview.due_on})`}</p>
        {preview.partial && <p>일부 지급으로 보입니다. 전체 환불액은 확인 전까지 비워 둘게요.</p>}
        <p>원문과 비교해 확인해 주세요. 다음 화면에서 실제 요청 여부와 약속 내용을 확인할 수 있어요.</p>
        <button type="button" className="sj-btn" disabled={busy} onClick={save}>검토할 후보로 저장</button>
      </>}
    </div>}
  </section>;
}
