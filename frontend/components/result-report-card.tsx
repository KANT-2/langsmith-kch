"use client";
// P0-07 돈을 지킨 결과 리포트 — GET /api/award/result-report (월간 요약 · PDF 다운로드).
// 확인된 환불 수령액 · 남은 미회수액 · 잠재적 예방 안내(금액 아님)를 절대 섞지 않는다.
import { useEffect, useState } from "react";
import { Chip } from "@/components/td/ui";
import { award, downloadFromApi, errorMessage, type ResultReport } from "@/lib/api";
import { monthValue, reportPdfName, wonKrw } from "@/lib/award";

export function ResultReportCard() {
  const [month, setMonth] = useState(monthValue());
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
      setMsg("결과 리포트 PDF를 내려받았어요 (한글 폰트 포함 · 개인정보 가림).");
    } catch (e) { setFail(errorMessage(e)); }
    finally { setBusy(false); }
  }

  return (
    <section className="card tight mt-16" aria-label="돈을 지킨 결과 리포트">
      <div className="row between" style={{ gap: 8, flexWrap: "wrap", alignItems: "baseline" }}>
        <h3 style={{ fontSize: 15 }}>돈을 지킨 결과 리포트</h3>
        <label className="cap">월 <input className="inp" type="month" value={month} onChange={(e) => setMonth(e.target.value)} aria-label="리포트 월" /></label>
      </div>
      {d && (
        <>
          <p className="cap mt-4">{d.disclaimer}</p>
          <ul className="cap mt-8" style={{ paddingLeft: 18 }}>
            {d.summary.map((s) => <li key={s.label}><b>{s.label}</b> · {s.value}</li>)}
          </ul>
          {d.confirmed_received.items.length > 0 && (
            <div className="mt-8">
              <p className="cap" style={{ fontWeight: 700 }}>확인된 환불 수령액 (실제 확인된 돈)</p>
              {d.confirmed_received.items.map((i) => (
                <p key={i.case_id} className="cap">{i.where ?? i.pass_id} · {wonKrw(i.received_total)} (이번 달 {wonKrw(i.received_this_month)}) · {i.source}</p>
              ))}
            </div>
          )}
          {d.remaining_unrecovered.items.length > 0 && (
            <div className="mt-8">
              <p className="cap" style={{ fontWeight: 700 }}>남은 미회수액 (아직 받지 못한 돈)</p>
              {d.remaining_unrecovered.items.map((i) => (
                <p key={i.case_id} className="cap">{i.where ?? i.pass_id} · 남은 {wonKrw(i.remaining_amount)} · 받은 {wonKrw(i.received_amount)} · 예정일 {i.expected_refund_on} ({i.status})</p>
              ))}
            </div>
          )}
          {d.expected_unconfirmed.length > 0 && (
            <p className="cap mt-8">아직 확인되지 않은 금액 {d.expected_unconfirmed.length}건은 합계에 넣지 않았어요 (환불 확인 응답 전 단순 환산).</p>
          )}
          <div className="card tight mt-8" style={{ margin: 0 }}>
            <Chip tone="line" sm>잠재적 예방 안내 · 금액 아님</Chip>
            <p className="cap mt-4">{d.potential_prevention.note}</p>
            <p className="cap mt-4">{d.potential_prevention.items.map((i) => `${i.label} ${i.count}건`).join(" · ")}</p>
          </div>
          <p className="cap mt-8">
            AI가 실제로 한 일 · 맡긴 일 {d.ai_work.tasks_tracked}건(완료 {d.ai_work.tasks_completed}) · 도구 실행 {d.ai_work.tool_calls}번 ·
            재계획 {d.ai_work.replans}번 · 모델 호출 {d.ai_work.model_calls}번
          </p>
          {d.approval_history.length > 0 && (
            <details className="mt-4">
              <summary className="cap" style={{ cursor: "pointer" }}>승인·재계획 이력 {d.approval_history.length}건 보기</summary>
              <ul className="cap" style={{ paddingLeft: 18 }}>
                {d.approval_history.slice(-10).reverse().map((h, i) => <li key={i}>{h.kind} · {h.message}</li>)}
              </ul>
            </details>
          )}
        </>
      )}
      {fail && <div className="td-err mt-8" role="alert">{fail}</div>}
      {msg && <p className="cap mt-8" role="status">{msg}</p>}
      <div className="btn-row mt-12">
        <button type="button" className="btn pri sm" disabled={busy} onClick={pdf}>
          {busy ? "만드는 중…" : "월간 결과 리포트 PDF 내려받기"}
        </button>
      </div>
    </section>
  );
}
