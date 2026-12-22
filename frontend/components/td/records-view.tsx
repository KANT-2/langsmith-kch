"use client";
// R1 처리 기록 + R3 모의 보낸 편지함 (v1.5). 판단은 /api/cases, 시간순 기록은 /api/records, 모의 발송은 /api/outbox.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { ApprovalBundles } from "@/components/approval-bundles";
import { ResultReportCard } from "@/components/result-report-card";
import { TdIcon } from "./icon";
import { Chip, Dec, Peek } from "./ui";
import { api, errorMessage, v15, type LoanView } from "@/lib/api";
import { isDecisionLine, isLoanCaseId, recordDetail, recordLabel } from "@/lib/inbox";
import { ROUTE_LABEL } from "@/lib/presentation";
import { MOCK_SEND_NOTICE } from "@/lib/copy";
import type { Case, OutboxItem, Record as Log } from "@/lib/types";

type F = "all" | "ACTION" | "HOLD" | "SILENT" | "outbox";
const day = (iso: string) => new Date(iso).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "short" });
const time = (iso: string) => new Date(iso).toLocaleTimeString("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hour12: false });

// 기록 한 줄이 갈 화면. 공지 사건은 사건 화면, 빌려준 돈 사건은 그 약속 화면, 어느 약속인지 모르면 링크 없음.
function recordHref(caseId: string | null | undefined, loanOf: Map<string, string>) {
  if (!caseId) return null;
  if (!isLoanCaseId(caseId)) return `/cases/${encodeURIComponent(caseId)}`;
  const loanId = loanOf.get(caseId);
  return loanId ? `/loans/${encodeURIComponent(loanId)}` : null;
}

export function RecordsView({ initial }: { initial: F }) {
  const [data, setData] = useState<{ logs: Log[]; cases: Case[]; outbox: OutboxItem[]; loanOf: Map<string, string> } | null>(null);
  const [error, setError] = useState("");
  const [f, setF] = useState<F>(initial);
  useEffect(() => {
    const abort = new AbortController();
    // 빌려준 돈 목록은 기록의 loancase-… 를 해당 차용 화면으로 잇는 데만 써요. 못 불러와도 기록은 보여 줘요.
    // 목록(/api/loans)에는 사건이 없어서, 약속마다 상세(/api/loans/{id})를 한 번씩 읽어요. 빌려준 돈은 보통 몇 건뿐이에요.
    const quiet = <T,>(job: Promise<T>, fallback: T) => job.catch((e) => { if (e instanceof DOMException && e.name === "AbortError") throw e; return fallback; });
    const loans = quiet(v15.loans(abort.signal), [] as LoanView[])
      .then((list) => Promise.all(list.map((v) => quiet(v15.loan(v.loan.loan_id, abort.signal), v))));
    Promise.all([api.records(abort.signal), v15.cases(abort.signal), api.outbox(abort.signal), loans])
      .then(([logs, cases, outbox, loanViews]) => {
        const loanOf = new Map<string, string>();
        for (const v of loanViews) for (const c of v.cases ?? []) loanOf.set(c.case.case_id, v.loan.loan_id);
        if (!abort.signal.aborted) setData({ logs: logs.slice().reverse(), cases, outbox: outbox.slice().reverse(), loanOf });
      })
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
    <ApprovalBundles />
    <ResultReportCard />
    <div className="filters wrap mt-24" role="tablist" aria-label="기록 종류">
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
            <div><b style={{ fontSize: 14 }}>{(() => { const href = recordHref(r.case_id, data.loanOf); return href ? <Link href={href}>{recordLabel(r)}</Link> : recordLabel(r); })()}</b>
              {isDecisionLine(r) && k && <div className="srow" style={{ marginTop: 6 }}><Dec d={k} /></div>}
              {recordDetail(r) && <details className="rec-detail"><summary>자세한 기록</summary><p>{recordDetail(r)}</p></details>}</div>
          </div></li>; })}</ul>
        : <p className="td-empty">{data.logs.length ? "이 조건에 맞는 기록이 없어요." : "아직 처리 기록이 없어요."}</p>}
    </div>}
  </>);
}
