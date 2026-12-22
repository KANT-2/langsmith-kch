"use client";
// P0-07 돈을 지킨 결과 리포트 — GET /api/award/result-report (월간 요약 · PDF 다운로드).
// 확인된 환불 수령액 · 남은 미회수액 · 잠재적 예방 안내(금액 아님)를 절대 섞지 않는다.
import { useEffect, useState } from "react";
import { Fold } from "@/components/td/flow";
import { MonthField } from "@/components/ui/time-field";
import { Kv } from "@/components/td/ui";
import { award, downloadFromApi, errorMessage, type ResultReport } from "@/lib/api";
import { monthValue, reportPdfName, wonKrw } from "@/lib/award";
import { easyDates, formatDate } from "@/lib/copy";

export function ResultReportCard() {
  const [now] = useState(monthValue());
  const [month, setMonth] = useState(now);
  const [d, setD] = useState<ResultReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [fail, setFail] = useState("");
  const [msg, setMsg] = useState("");

  useEffect(() => {
    const ac = new AbortController();
    award.resultReport(month, ac.signal).then((out) => { if (!ac.signal.aborted) { setD(out); setFail(""); } })
      .catch((e) => { if (!(e instanceof DOMException && e.name === "AbortError")) setFail(errorMessage(e)); });
    return () => ac.abort();
  }, [month]);

  async function pdf() {
    setBusy(true); setFail(""); setMsg("");
    try {
      await downloadFromApi(`/api/award/result-report?format=pdf&month=${encodeURIComponent(month)}`, reportPdfName(month));
      setMsg("PDF를 내려받았어요.");
    } catch (e) { setFail(errorMessage(e)); }
    finally { setBusy(false); }
  }

  return <Fold title="이번 달 돈 정리" sub="확인된 돈과 아직 못 받은 돈을 나눠 봐요">
    <MonthField label="어느 달을 볼까요?" value={month} thisMonth={now} onChange={setMonth} />
    {d ? <div className="mt-12 report-ledger">
      <Kv k="받은 환불" v={wonKrw(d.confirmed_received.total)} small={`이 달에 받은 돈 ${wonKrw(d.confirmed_received.this_month)}`} />
      <Kv k="아직 못 받은 돈" v={wonKrw(d.remaining_unrecovered.total)} small="안 쓴 수업 가치 기준 · 돌려받을 돈은 센터 답을 받아야 정해져요" />
      {d.confirmed_repayments && <Kv k="받은 상환" v={wonKrw(d.confirmed_repayments.total)} small={`이 달에 받은 돈 ${wonKrw(d.confirmed_repayments.this_month)}`} />}
      {d.loan_receivables && <Kv k="아직 못 받은 빌려준 돈" v={wonKrw(d.loan_receivables.total)} />}
      <Kv k="챙기는 이용권" v={`${d.managed_contracts.length}건`} />
      {d.expected_unconfirmed.length > 0 && <p className="sub mt-8">아직 확인되지 않은 금액 {d.expected_unconfirmed.length}건은 넣지 않았어요.</p>}
      {(d.confirmed_received.items.length > 0 || d.remaining_unrecovered.items.length > 0) && <details className="rec-detail"><summary>받은 돈과 남은 돈의 내역</summary><ul className="plain">
        {d.confirmed_received.items.map((i) => <li key={`r-${i.case_id}`}>{i.where ?? "이용권"} · 받은 돈 {wonKrw(i.received_total)}</li>)}
        {d.remaining_unrecovered.items.map((i) => <li key={`u-${i.case_id}`}>{i.where ?? "이용권"} · 남은 돈 {wonKrw(i.remaining_amount)}{i.expected_refund_on ? ` · ${formatDate(i.expected_refund_on)} 확인` : ""}</li>)}</ul></details>}
      {d.approval_history.length > 0 && <details className="rec-detail"><summary>승인하고 계획이 바뀐 기록 {d.approval_history.length}건</summary><ul className="plain">{d.approval_history.slice(-10).reverse().map((h, i) => <li key={i}>{easyDates(h.message)}</li>)}</ul></details>}
      <p className="cap mt-8">미리 알려 드려서 막은 돈은 셀 수 없어서 말하지 않아요. 모의 보낸 편지함은 실제로 보낸 것이 아니에요.</p>
    </div> : !fail && <p className="sub mt-12" role="status">기록을 모으고 있어요.</p>}
    {fail && <div className="td-err mt-8" role="alert">{fail}</div>}
    <button type="button" className="btn sec mt-12" disabled={busy || !d} onClick={pdf}>{busy ? "만들고 있어요…" : "PDF로 내려받기"}</button>
    {msg && <p className="sub mt-8" role="status">{msg}</p>}
  </Fold>;
}
