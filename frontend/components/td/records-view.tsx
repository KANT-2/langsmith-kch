"use client";
// R1 처리 기록 + R3 모의 보낸 편지함 (v1.5). 판단은 /api/cases, 시간순 기록은 /api/records, 모의 발송은 /api/outbox.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "./icon";
import { Chip, Dec, Peek } from "./ui";
import { api, errorMessage, v15 } from "@/lib/api";
import { recordLabel } from "@/lib/inbox";
import { ROUTE_LABEL } from "@/lib/presentation";
import { MOCK_SEND_NOTICE } from "@/lib/copy";
import type { Case, OutboxItem, Record as Log } from "@/lib/types";

type F = "all" | "ACTION" | "HOLD" | "SILENT" | "outbox";
const day = (iso: string) => new Date(iso).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "short" });
const time = (iso: string) => new Date(iso).toLocaleTimeString("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hour12: false });

export function RecordsView({ initial }: { initial: F }) {
  const [data, setData] = useState<{ logs: Log[]; cases: Case[]; outbox: OutboxItem[] } | null>(null);
  const [error, setError] = useState("");
  const [f, setF] = useState<F>(initial);
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([api.records(abort.signal), v15.cases(abort.signal), api.outbox(abort.signal)])
      .then(([logs, cases, outbox]) => { if (!abort.signal.aborted) setData({ logs: logs.slice().reverse(), cases, outbox: outbox.slice().reverse() }); })
      .catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, []);
  const shell = (b: React.ReactNode) => <ProductShell current="/records" title="처리 기록">{b}</ProductShell>;
  if (error) return shell(<div className="td-err" role="alert">{error}</div>);
  if (!data) return shell(<p className="sub" role="status">기록을 불러오고 있어요.</p>);
  const dec = new Map(data.cases.map((c) => [c.case_id, c.decision]));
  const rows = data.logs.filter((r) => f === "all" || (f !== "outbox" && r.kind === "decided" && r.case_id && dec.get(r.case_id) === f));
  return shell(<>
    <div className="card mint-soft with-peek" style={{ marginTop: 58 }}><Peek k="E07" pos="tr" />
      <div className="row" style={{ gap: 18 }}>
        <div><p className="cap">판단</p><div className="mid num">{data.cases.length}<small>건</small></div></div>
        <div><p className="cap">외부 발송</p><div className="mid num" style={{ color: "var(--forest-600)" }}>0<small>건</small></div></div>
      </div>
      <button type="button" className="agent-strip mt-16" style={{ background: "rgba(255,255,255,.7)" }} onClick={() => setF("outbox")}><TdIcon name="mail" /><span><b>모의 보낸 편지함</b> · 승인한 요청서 {data.outbox.length}건</span><TdIcon name="right" /></button>
    </div>
    <div className="filters mt-20" role="tablist" aria-label="기록 종류">
      {([["all", "전체 기록"], ["ACTION", "알림 보냄"], ["HOLD", "보류"], ["SILENT", "조용히 지나감"], ["outbox", `모의 발송함 ${data.outbox.length}`]] as [F, string][])
        .map(([v, l]) => <button key={v} type="button" role="tab" aria-selected={f === v} onClick={() => setF(v)}>{l}</button>)}
    </div>
    {f === "outbox" ? <>
      <p className="sub mt-12">{MOCK_SEND_NOTICE}</p>
      {data.outbox.length ? data.outbox.map((o) => <div key={o.outbox_id} className="outbox mt-12"><div className="row between"><b>{ROUTE_LABEL[o.route]} 요청서</b><Chip tone="forest">모의 발송함에 저장됨</Chip></div>
        <p className="sub mt-8">{new Date(o.saved_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })} 저장</p></div>)
        : <p className="td-empty">모의 발송함에 저장된 요청서가 없어요.</p>}
    </> : <div className="card mt-12" style={{ padding: "6px 20px" }}>
      {rows.length ? <ul className="audit">{rows.map((r, i) => { const d = day(r.at); const head = i === 0 || d !== day(rows[i - 1].at); const k = r.case_id ? dec.get(r.case_id) : undefined;
        return <li key={r.record_id} style={{ display: "contents" }}>
          {head && <span className="cap" style={{ display: "block", fontWeight: 700, padding: "14px 0 2px" }}>{d}</span>}
          <div className="audit-row" style={{ display: "grid", gridTemplateColumns: "48px 1fr", gap: 10, padding: "12px 0", borderTop: "1px solid var(--line-2)" }}>
            <time className="cap num">{time(r.at)}</time>
            <div><b style={{ fontSize: 14 }}>{r.case_id ? <Link href={`/cases/${encodeURIComponent(r.case_id)}`}>{recordLabel(r)}</Link> : recordLabel(r)}</b>
              {r.kind === "decided" && k && <div className="srow" style={{ marginTop: 6 }}><Dec d={k} /></div>}</div>
          </div></li>; })}</ul>
        : <p className="td-empty">{data.logs.length ? "이 조건에 맞는 기록이 없어요." : "아직 처리 기록이 없어요."}</p>}
    </div>}
  </>);
}
