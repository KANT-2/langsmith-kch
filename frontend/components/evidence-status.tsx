"use client";
// N08 근거 유효기간·정기 재검증 현황. 재검증은 알림·검토 기록만 만들고 판단·요청서를 자동으로 바꾸지 않는다.
import { useCallback, useEffect, useState } from "react";
import { errorMessage, p0b, type EvidenceStatus } from "@/lib/api";

export function EvidenceStatusCard() {
  const [s, setS] = useState<EvidenceStatus | null>(null);
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback((signal?: AbortSignal) => {
    Promise.all([p0b.evidenceStatus(signal), p0b.evidenceRevalidations(signal)])
      .then(([st, list]) => { setS(st); setItems(list.items); })
      .catch((e) => { if (!(e instanceof DOMException && e.name === "AbortError")) setError(errorMessage(e)); });
  }, []);
  useEffect(() => { const ac = new AbortController(); load(ac.signal); return () => ac.abort(); }, [load]);
  async function run(fn: () => Promise<string>) {
    setBusy(true); setError(""); setMsg("");
    try { setMsg(await fn()); load(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }
  if (error && !s) return <div className="td-err mt-12" role="alert">{error}</div>;
  if (!s) return <p className="sub mt-12" role="status">근거 유효기간을 확인하고 있어요.</p>;
  return <section className="card tight mt-16" aria-label="근거 유효기간과 재검증">
    <h3 style={{ fontSize: 16 }}>근거 유효기간 · 재검증</h3>
    <p className="sub mt-8">기록된 근거 {s.refs}개 · 검토할 변경 {s.open_findings}건 (전체 {s.findings}건) · 주기 {s.interval_days}일</p>
    <p className="cap mt-8">{s.last_run_on ? `마지막 확인 ${s.last_run_on}` : "아직 재검증한 기록이 없어요"} · {s.next_due_on ? `다음 확인 ${s.next_due_on}` : "다음 확인일 없음"}{s.due ? " · 지금 확인할 때예요" : ""}</p>
    <p className="cap mt-8">{s.note}</p>
    {msg && <p className="cap mt-8" role="status">{msg}</p>}
    {error && <p className="td-err mt-8" role="alert">{error}</p>}
    <div className="btn-row mt-12">
      <button type="button" className="btn sec sm" disabled={busy} onClick={() => run(async () => {
        const r = await p0b.evidenceRevalidate();
        return `근거 ${r.checked}개를 확인했어요. 새로 검토할 변경 ${r.new_findings}건.`;
      })}>{busy ? "확인 중…" : "지금 재검증"}</button>
      <button type="button" className="btn sec sm" disabled={busy} onClick={() => run(async () => {
        const r = await p0b.evidenceSync();
        return `요청서 인용 ${r.added}개를 근거 목록에 더했어요 (전체 ${r.refs}개).`;
      })}>요청서 인용 모으기</button>
    </div>
    {items.length > 0 && <ul className="cap mt-12" style={{ paddingLeft: 18 }}>{items.slice(-5).reverse().map((f, i) => <li key={i}>{String(f.message ?? f.status ?? "검토가 필요해요")}</li>)}</ul>}
  </section>;
}
