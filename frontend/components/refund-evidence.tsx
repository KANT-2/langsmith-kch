"use client";
import { useState } from "react";
import { request } from "@/lib/api";
import type { RefundReceipt } from "@/lib/refunds";

export function RefundEvidence({ refundId, receipt, version, onChanged }: {
  refundId: string; receipt: RefundReceipt; version: number; onChanged: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reason, setReason] = useState("");
  const items = receipt.evidence_items?.length ? receipt.evidence_items
    : receipt.evidence_ref && receipt.evidence_hash
      ? [{ evidence_id: "legacy-" + receipt.receipt_id, evidence_ref: receipt.evidence_ref,
           evidence_hash: receipt.evidence_hash, withdrawn: false }] : [];
  const path = `/api/refunds/${encodeURIComponent(refundId)}/receipts/${encodeURIComponent(receipt.receipt_id)}/evidence`;
  async function attach(file: File | undefined) {
    if (!file || busy) return;
    setBusy(true); setError("");
    try {
      const bytes = await file.arrayBuffer();
      const digest = await crypto.subtle.digest("SHA-256", bytes);
      const hash = Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, "0")).join("");
      await request(path, { method: "POST", body: JSON.stringify({
        evidence_id: crypto.randomUUID(), evidence_ref: file.name, evidence_hash: hash,
        expected_receipt_version: version,
      }) });
      onChanged();
    } catch { setError("증빙을 추가하지 못했어요. 이미 등록한 자료인지 확인해 주세요."); }
    finally { setBusy(false); }
  }
  async function withdraw(evidenceId: string) {
    if (!reason.trim() || busy) return;
    setBusy(true); setError("");
    try {
      await request(path + "/" + encodeURIComponent(evidenceId) + "/withdraw", {
        method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ reason, expected_receipt_version: version }),
      });
      setReason(""); onChanged();
    } catch { setError("증빙을 철회하지 못했어요. 최신 기록을 다시 확인해 주세요."); }
    finally { setBusy(false); }
  }
  return <details><summary>이 거래의 증빙 관리</summary>
    <p>같은 거래를 증명하는 자료만 추가해 주세요. 파일 자체는 저장하지 않고 이름과 해시만 기록해요.</p>
    <label>같은 거래의 증빙 추가 <input type="file" disabled={busy} onChange={(e) => { void attach(e.target.files?.[0]); e.target.value = ""; }} /></label>
    <label>철회 이유 <input value={reason} onChange={(e) => setReason(e.target.value)} /></label>
    <ul>{items.map((e) => <li key={e.evidence_id}>{e.evidence_ref} · {e.withdrawn ? "철회됨" : "유효"}
      {!e.withdrawn && <button type="button" disabled={busy || !reason.trim()} onClick={() => withdraw(e.evidence_id)}>이 증빙만 철회</button>}
    </li>)}</ul>
    {error && <p role="alert">{error}</p>}
  </details>;
}
