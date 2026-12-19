"use client";
// S17 환불 진행 상세 (/refunds/[id]). A12 타임라인 + 상태별 안내 + 시트(N6 · H9 · A13).
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Banner, Button, Callout, Chip, DataTable, Icon, SectionHeader, Stat, Stats, Timeline } from "@/components/ui";
import { ProductShell } from "./product-shell";
import { QuotedReply, RefundSheet } from "./refund-sheet";
import { RefundPlanReview } from "./refund-plan-review";
import { RefundEvidence } from "./refund-evidence";
import { RefundSchedule } from "./refund-schedule";
import { refundApi, refundErrorMessage, refundSource, request } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/copy";
import {
  amountLabel, dueLabel, holdReasons, isCorrected, PHASE_CHIP, primaryAction, RECEIPT_LABEL, refundHeadline,
  refundPhase, refundTimeline, toRefund, todayIso, type Refund, type RefundContext, type RefundReceipt, type RefundView, type SheetStep,
} from "@/lib/refunds";

export function RefundScreen({ id }: { id: string }) {
  const [refund, setRefund] = useState<Refund | null>(null);
  const [error, setError] = useState("");
  const [step, setStep] = useState<SheetStep | null>(null);
  const [attach, setAttach] = useState<RefundReceipt | null>(null);
  const [ctx, setCtx] = useState<RefundContext>({});
  const [notice, setNotice] = useState<{ tone: "done" | "warn"; text: string } | null>(null);
  const [reload, setReload] = useState(0);
  const [correction, setCorrection] = useState("");
  const [correctionDate, setCorrectionDate] = useState("");
  const [correcting, setCorrecting] = useState(false);
  const [correctionAmount, setCorrectionAmount] = useState("");
  const [correctionDue, setCorrectionDue] = useState("");
  const noticeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const abort = new AbortController();
    (async () => {
      const view = await refundApi.get(id, abort.signal);
      const context = await refundApi.context(view, abort.signal);
      if (abort.signal.aborted) return;
      setCtx(context); setRefund(toRefund(view, context)); setError("");
    })().catch((e) => { if (!abort.signal.aborted) setError(refundErrorMessage(e)); });
    return () => abort.abort();
  }, [id, reload]);

  // 시트를 닫고 결과를 알릴 때 초점을 결과 문구로 옮깁니다(연 버튼이 사라지는 완료 상태에서도 초점을 잃지 않게).
  useEffect(() => { if (notice) noticeRef.current?.focus(); }, [notice]);

  if (!refund) return <ProductShell current="/">
    <Link href="/" className="sj-btn sj-btn--text">← 홈으로</Link>
    {error ? <Banner title={error}><Button variant="text" onClick={() => { setError(""); setReload((n) => n + 1); }}>다시 불러오기</Button></Banner>
      : <p role="status">환불 진행을 불러오고 있어요.</p>}
  </ProductShell>;

  const phase = refundPhase(refund);
  const chip = PHASE_CHIP[phase];
  const head = refundHeadline(refund);
  const action = primaryAction(refund);
  const reasons = holdReasons(refund);
  const candidate = phase === "candidate";
  const shownDue = candidate ? refund.candidate?.due_on : refund.due_on;
  const shownAmount = candidate ? refund.candidate?.amount : refund.amount;
  const previous = refund.terms_history[refund.terms_history.length - 1];
  const canChangeDue = (phase === "scheduled" || phase === "awaiting" || phase === "no_response") && !refund.pending_terms;
  const open = (next: SheetStep, receipt: RefundReceipt | null = null) => { setNotice(null); setAttach(receipt); setStep(next); };
  const drafts = refund.followups.filter((f) => f.status === "pending_approval");
  async function correctConversation() {
    const latest = refund?.replies[refund.replies.length - 1];
    if (!refund || !latest || !correction.trim() || !correctionDate || correcting) return;
    setCorrecting(true); setNotice(null);
    try {
      await request(`/api/refunds/${encodeURIComponent(refund.refund_id)}/conversation-corrections`, {
        method: "POST", body: JSON.stringify({ text: correction, message_date: correctionDate,
          corrects_reply_id: latest.reply_id, expected_terms_version: refund.terms_version,
          ...(correctionAmount ? { proposed_amount: Number(correctionAmount) } : {}),
          ...(correctionDue ? { proposed_due_on: correctionDue } : {}) }),
      });
      setCorrection(""); setCorrectionDate(""); setCorrectionAmount(""); setCorrectionDue("");
      setNotice({ tone: "done", text: "정정 내용을 기록했어요. 금액과 날짜를 다시 확인해 주세요." });
      setReload((n) => n + 1);
    } catch {
      setNotice({ tone: "warn", text: "정정을 저장하지 못했어요. 최신 내용을 다시 확인해 주세요." });
    } finally { setCorrecting(false); }
  }

  return <ProductShell current="/">
    <Link href="/" className="sj-btn sj-btn--text">← 홈으로</Link>
    <SectionHeader level="display" eyebrow={`환불 진행 · ${refund.business_name}`} title={head.title} lead={head.lead} />
    <div className="refund-status">
      {refund.pending_terms ? <Chip tone="due">조건 확인 대기</Chip> : phase === "completed"
        ? <span className="refund-stamp"><Icon name="check" />약속 완료</span>
        : <Chip tone={chip.tone}>{chip.label}</Chip>}
      <span className="sj-caption">{formatDate(refund.as_of)} 기준{refundSource() === "fixture" ? " · 연습용 자료로 보여 드려요. 서버에 저장되지 않아요." : ""}</span>
    </div>

    {notice && <div className="product-section" ref={noticeRef} tabIndex={-1}><Banner tone={notice.tone} title={notice.text} /></div>}

    {candidate && refund.decision === "HOLD" && <div className="product-section"><Banner title="확인이 더 필요해요">
      {reasons.join(" ")}{refund.checklist.length > 0 && <> 확인할 것: {refund.checklist.join(" · ")}</>}
    </Banner></div>}
    {phase === "no_response" && <div className="product-section"><Banner tone="quiet" title="같은 기한으로는 다시 알리지 않아요">
      {refund.last_asked_on ? `${formatDate(refund.last_asked_on)}에 한 번 여쭤봤어요. ` : ""}받으셨거나 기한이 바뀌었다면 직접 알려 주세요.
    </Banner></div>}
    {isCorrected(refund) && previous && phase !== "completed" && <div className="product-section"><Banner title="기한이 바뀌었어요">
      <span className="refund-change"><del><span className="sj-sr">이전 기한 </span>{dueLabel(previous.due_on)}</del> → <b><span className="sj-sr">새 기한 </span>{dueLabel(refund.due_on)}</b> · 조건 버전 {refund.terms_version}</span>
      <br />이전 기한으로 잡혀 있던 알림은 쓰지 않아요.
    </Banner></div>}
    {refund.pending_terms && <div className="product-section"><Banner title="바뀐 조건을 확인해 주세요">
      {dueLabel(refund.due_on)} → {dueLabel(refund.pending_terms.due_on ?? refund.due_on)}. 확인 전까지 기존 조건을 보관해요.
      <Button variant="text" onClick={() => open("terms")}>정정 조건 확인하기</Button>
    </Banner></div>}
    {refund.reasons.includes("receipt_unverified") && <div className="product-section"><Banner title="증빙을 올려 주세요">
      증빙을 확인하기 전 기록은 받은 금액에 더하지 않아요. 입금·취소 내역을 함께 기록해 주세요.
    </Banner></div>}

    {!refund.pending_terms && (action || canChangeDue) && <div className="product-actions">
      {action && <Button onClick={() => open(action.step)}>{action.label}</Button>}
      {canChangeDue && <Button variant="outline" onClick={() => open("changed")}>기한이 바뀌었어요</Button>}
    </div>}

    <section className="product-section" aria-label="금액과 날짜">
      <Stats>
        <Stat value={amountLabel(shownAmount)} label={candidate ? "답변에서 찾은 금액 · 확인 전" : "업체가 안내한 금액"} />
        <Stat value={formatMoney(refund.confirmed_received)} label="받은 금액 · 증빙 확인" />
        <Stat value={amountLabel(refund.remaining)} label={phase === "completed" ? "남은 금액 · 없음" : "남은 금액"} tone={refund.remaining === 0 ? "brand" : "due"} />
        <Stat value={dueLabel(shownDue)} label={candidate ? "예정일 후보 · 확인 전" : "업체가 안내한 날짜"} />
      </Stats>
      <div className="product-section"><Callout>받은 금액은 증빙을 확인한 것만 더해요.{refund.unused_value != null && ` 계약 기준 미사용 금액 ${formatMoney(refund.unused_value)}은 단순 환산이라 업체가 안내한 금액과 다를 수 있어 서로 더하지 않아요.`}</Callout></div>
    </section>

    <SectionHeader title="환불 진행" lead="요청서 준비부터 수령까지 지금 어디에 있는지 보여 드려요." />
    <Timeline points={refundTimeline(refund)} />
    <RefundPlanReview refundId={refund.refund_id} termsVersion={refund.terms_version}
      currentAmount={refund.amount} hasLinked={!!refund.schedule && Object.keys(refund.schedule.allocations).length > 0}
      onChanged={() => setReload((n) => n + 1)} />
    {refund.schedule && <RefundSchedule refundId={refund.refund_id} schedule={refund.schedule}
      receipts={refund.receipts} receiptVersion={refund.receipt_version}
      onChanged={() => setReload((n) => n + 1)} />}

    <SectionHeader title={refund.replies.some((r) => r.conversation_context) ? "사용자가 입력한 대화" : "업체 답변 원문"}
      lead="입력한 내용을 다시 확인할 수 있어요. 추출된 내용은 사용자 확인 전 후보예요." />
    {refund.replies.slice().reverse().map((reply) =>
      <QuotedReply key={reply.reply_id} reply={reply} label={<>{`기록된 내용 · ${formatDate(reply.message_date)}`}{reply.corrects_reply_id && <> · <Chip tone="due">정정 내용</Chip></>}</>} />)}
    {refund.status !== "cancelled" && !refund.pending_terms && refund.replies.length > 0 && <details className="product-section">
      <summary>제가 말한 내용을 정정할게요</summary>
      <label htmlFor="refund-correction">어떤 내용이 달라졌나요?</label>
      <textarea id="refund-correction" rows={3} maxLength={5000} value={correction}
        onChange={(e) => setCorrection(e.target.value)} />
      <label htmlFor="refund-correction-date">정정한 날짜</label>
      <input id="refund-correction-date" type="date" max={todayIso()} value={correctionDate}
        onChange={(e) => setCorrectionDate(e.target.value)} />
      {!candidate && <>
        <label htmlFor="refund-correction-amount">바뀐 전체 환불 약속액</label>
        <input id="refund-correction-amount" type="number" min="1" step="1" value={correctionAmount}
          onChange={(e) => setCorrectionAmount(e.target.value)} />
        <label htmlFor="refund-correction-due">바뀐 전체 지급일</label>
        <input id="refund-correction-due" type="date" value={correctionDue}
          onChange={(e) => setCorrectionDue(e.target.value)} />
        <p>바꾸지 않는 항목은 비워 두세요.</p>
      </>}
      <p>이전 내용은 이력에 남고, 금액과 날짜는 다시 확인해요.</p>
      <Button disabled={correcting || !correction.trim() || !correctionDate ||
        (!candidate && !correctionAmount && !correctionDue) ||
        (!!correctionAmount && (!Number.isSafeInteger(Number(correctionAmount)) || Number(correctionAmount) < 1))}
        onClick={correctConversation}>정정 내용 기록</Button>
    </details>}

    <SectionHeader title="받은 기록" />
    <DataTable<RefundReceipt> rows={refund.receipts} rowKey={(r) => r.receipt_id} empty="아직 받은 기록이 없어요." columns={[
      { key: "on", header: "받은 날짜", render: (r) => formatDate(r.on) },
      { key: "amount", header: "금액", render: (r) => formatMoney(r.amount) },
      { key: "evidence", header: "증빙", render: (r) => <>{r.evidence_ref || "없음"}
        {r.status !== "reversed" && <RefundEvidence refundId={refund.refund_id} receipt={r}
          version={refund.receipt_version} onChanged={() => setReload((n) => n + 1)} />}</> },
      { key: "status", header: "반영", render: (r) => r.status === "pending" && refund.status === "active"
        ? <>{RECEIPT_LABEL[r.status]} <Button variant="text" size="sm" onClick={() => open("receipt", r)}>증빙 붙이기</Button></> : RECEIPT_LABEL[r.status] },
    ]} />

    {drafts.length > 0 && <>
      <SectionHeader title="업체에 보낼 확인 문의 초안" lead="약속씨가 보내지 않아요. 내용을 확인해 직접 보내 주세요." />
      {drafts.map((f) => <div key={f.draft_id} className="product-draft-body">{f.body}</div>)}
    </>}

    {refund.terms_history.length > 0 && <>
      <SectionHeader title="바뀐 조건" />
      <ul className="refund-history">
        {refund.terms_history.slice().reverse().map((t) => <li key={t.version}>
          <span className="sj-caption">조건 버전 {t.version} · {formatDate(t.replaced_on)}에 바뀜</span><br />
          <del><span className="sj-sr">이전 조건 </span>{dueLabel(t.due_on)} · {amountLabel(t.amount)}</del>
        </li>)}
      </ul>
    </>}

    <div className="product-section"><Callout lead="약속씨는">업체에 대신 연락하거나 돈을 옮기지 않아요. 업체가 안내한 날짜와 받은 기록만 챙겨요.</Callout></div>

    <RefundSheet key={`${refund.refund_id}-${refund.terms_version}-${refund.receipt_version}-${refund.status}-${attach?.receipt_id ?? ""}`}
      refund={refund} step={step} attach={attach} toModel={(view: RefundView) => toRefund(view, ctx)} onStep={setStep} onClose={() => setStep(null)}
      onDone={(next, text) => { setRefund(next); setStep(null); setNotice({ tone: "done", text }); }}
      onStale={() => { setStep(null); setNotice({ tone: "warn", text: "다른 화면에서 먼저 바뀌었어요. 최신 내용을 다시 불러왔어요." }); setReload((n) => n + 1); }} />
  </ProductShell>;
}
