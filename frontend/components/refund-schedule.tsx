"use client";
import { useState } from "react";
import { request } from "@/lib/api";
import type { RefundReceipt, SavedSchedule } from "@/lib/refunds";

const labels = { paid: "수령 확인", partial: "일부 수령", partial_overdue: "일부 수령 · 기한 지남", overdue: "기한 지남",
  scheduled: "예정", review_required: "일정 재확인 필요" };

export function RefundSchedule({ refundId, schedule, receipts, receiptVersion, onChanged }: {
  refundId: string; schedule: SavedSchedule; receipts: RefundReceipt[];
  receiptVersion: number; onChanged: () => void;
}) {
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function link(installmentId: string, unlinkId?: string) {
    const receiptId = unlinkId || selected[installmentId];
    if (!receiptId || busy) return;
    setBusy(true); setError("");
    try {
      await request(`/api/refunds/${encodeURIComponent(refundId)}/schedule/${encodeURIComponent(installmentId)}/receipts` + (unlinkId ? "/unlink" : ""), {
        method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ receipt_id: receiptId, expected_terms_version: schedule.terms_version,
          expected_receipt_version: receiptVersion }),
      });
      onChanged();
    } catch { setError("회차에 수령 기록을 연결하지 못했어요. 금액과 최신 상태를 확인해 주세요."); }
    finally { setBusy(false); }
  }
  const available = receipts.filter((r) => r.status === "confirmed" && !schedule.allocations[r.receipt_id]);
  return <section className="product-section" aria-label="회차별 환불 약속">
    <h2>회차별 지급 약속</h2>
    <p>기존 약속액 {schedule.original_amount == null ? "확인 필요" : schedule.original_amount.toLocaleString("ko-KR") + "원"} ·
      새 합의액 {schedule.agreed_total.toLocaleString("ko-KR")}원</p>
    <p>{schedule.as_of} 기준 · 지급일이 지나도 입금 여부를 자동으로 확인하지 않아요.</p>
    <p>입금을 받았다면 먼저 이 화면의 ‘받은 기록’에 증빙과 함께 등록한 다음 해당 회차에 연결해 주세요.</p>
    {schedule.stale && <p role="alert">환불 조건이 바뀌어 일정을 다시 확인해야 해요.</p>}
    {error && <p role="alert">{error}</p>}
    <ol>{schedule.installments.map((item, index) => <li key={item.installment_id}>
      <p>{index + 1}회 · {item.due_on} · 약속 {item.amount.toLocaleString("ko-KR")}원 · {labels[item.status]}</p>
      <p>연결된 유효 수령 {item.received.toLocaleString("ko-KR")}원 · 남은 금액 {item.remaining.toLocaleString("ko-KR")}원</p>
      {item.receipt_ids.map((id) => <p key={id}>연결한 수령 기록 {id}{" "}
        {!schedule.stale && <button type="button" disabled={busy} onClick={() => link(item.installment_id, id)}>연결 해제</button>}</p>)}
      {!schedule.stale && item.remaining > 0 && available.length > 0 && <>
        <label htmlFor={item.installment_id}>확인된 수령 기록 연결</label>
        <select id={item.installment_id} value={selected[item.installment_id] || ""}
          onChange={(e) => setSelected({ ...selected, [item.installment_id]: e.target.value })}>
          <option value="">수령 기록을 선택해 주세요</option>
          {available.map((r) => <option key={r.receipt_id} value={r.receipt_id}>{r.on} · {r.amount.toLocaleString("ko-KR")}원</option>)}
        </select>
        <button type="button" disabled={busy || !selected[item.installment_id]} onClick={() => link(item.installment_id)}>이 회차에 연결</button>
      </>}
    </li>)}</ol>
  </section>;
}
