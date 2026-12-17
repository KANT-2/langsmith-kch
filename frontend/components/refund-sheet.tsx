"use client";
// 환불 후속 추적 시트 하나로 세 화면을 단계 전환합니다.
// N6 후속 약속 발견(discover) · H9 예정일 확인(check → changed) · A13 수령 기록(receipt).
// 돈을 옮기거나 업체에 연락하는 버튼은 없습니다. 모든 결과는 서버(또는 연습용 대역)가 판정합니다.
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Banner, Button, Callout, Sheet, TextArea, TextField, Upload } from "@/components/ui";
import { ApiError, errorMessage, refundApi } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/copy";
import { amountLabel, dueLabel, holdReasons, parseWon, type Refund, type RefundReply, type SheetStep } from "@/lib/refunds";

const TITLE: { [key in SheetStep]: string } = {
  discover: "환불 약속으로 등록할까요?",
  check: "환불을 받으셨나요?",
  receipt: "받은 환불을 기록해요",
  changed: "바뀐 기한을 알려 주세요",
};

/** 원문에서 근거로 쓴 글자만 형광펜으로 칠합니다. */
export function QuotedReply({ reply, label }: { reply: RefundReply; label?: ReactNode }) {
  const marks = [reply.due_quote, reply.amount_quote].filter((q): q is string => !!q && reply.body.includes(q));
  const parts: ReactNode[] = [];
  let rest = reply.body;
  let key = 0;
  while (rest) {
    const hits = marks.map((m) => ({ m, i: rest.indexOf(m) })).filter((h) => h.i >= 0).sort((a, b) => a.i - b.i);
    if (!hits.length) { parts.push(rest); break; }
    const { m, i } = hits[0];
    if (i > 0) parts.push(rest.slice(0, i));
    parts.push(<span className="sj-hl" key={key++}>{m}</span>);
    rest = rest.slice(i + m.length);
  }
  return <blockquote className="notice-quote">
    <strong>{label ?? `업체 답변 · ${formatDate(reply.message_date)}`}</strong>
    <p>{parts}</p>
  </blockquote>;
}

function Check({ checked, onChange, label, hint, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string; disabled?: boolean }) {
  const id = useId();
  return <label className="refund-check" htmlFor={id}>
    <input id={id} type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} aria-describedby={hint ? `${id}-hint` : undefined} />
    <span><b>{label}</b>{hint && <span id={`${id}-hint`} className="sj-caption" style={{ display: "block" }}>{hint}</span>}</span>
  </label>;
}

export function RefundSheet({ refund, step, onStep, onClose, onDone, onStale }: {
  refund: Refund;
  step: SheetStep | null;
  onStep: (step: SheetStep) => void;
  onClose: () => void;
  onDone: (next: Refund, message: string) => void;
  onStale: () => void;
}) {
  const formId = useId();
  const body = useRef<HTMLDivElement>(null);
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [cameFromCheck, setCameFromCheck] = useState(false);
  const cand = refund.candidate;
  const conflict = refund.reasons.includes("amount_conflict");
  // N6
  const [due, setDue] = useState(cand?.due_on ?? "");
  const [amount, setAmount] = useState(cand?.amount && !conflict ? String(cand.amount) : "");
  const [requested, setRequested] = useState(refund.request_confirmed);
  const [remind, setRemind] = useState(true);
  // A13
  const [kind, setKind] = useState<"full" | "partial">("full");
  const [got, setGot] = useState(refund.remaining ? String(refund.remaining) : "");
  const [on, setOn] = useState(refund.as_of);
  const [evidence, setEvidence] = useState<string | null>(null);
  // H9 → 기한 변경
  const [newDue, setNewDue] = useState("");
  const [replyBody, setReplyBody] = useState("");
  const [touched, setTouched] = useState(false);

  // 단계가 바뀌면 새 단계의 첫 입력으로 초점을 옮깁니다(시트 자체의 초점 가두기는 그대로).
  const first = useRef(true);
  useEffect(() => {
    if (!step) { first.current = true; return; }
    if (first.current) { first.current = false; return; }
    const target = body.current?.querySelector<HTMLElement>("input:not([disabled]), textarea, button:not([disabled])");
    (target ?? body.current)?.focus();
  }, [step]);

  function go(next: SheetStep) {
    setError(""); setTouched(false);
    setCameFromCheck(step === "check");
    if (next === "receipt") { setKind("full"); setGot(refund.remaining ? String(refund.remaining) : ""); }
    onStep(next);
  }

  async function run(call: () => Promise<Refund>, message: (r: Refund) => string) {
    if (lock.current) return;
    lock.current = true; setPending(true); setError("");
    try {
      const next = await call();
      onDone(next, message(next));
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) { setError("다른 화면에서 먼저 바뀌었어요. 최신 내용을 다시 불러왔어요."); onStale(); }
      else setError(errorMessage(e));
    } finally { lock.current = false; setPending(false); }
  }

  const amountValue = amount.trim() ? parseWon(amount) : null;
  const amountError = amount.trim() && amountValue == null ? "금액을 숫자로 적어 주세요. 예: 1,920,000" : undefined;
  const gotValue = parseWon(got);
  const gotError = touched && gotValue == null ? "받은 금액을 숫자로 적어 주세요." : undefined;
  const dueError = touched && !due ? "날짜를 입력해야 예정일에 확인할 수 있어요." : undefined;
  const newDueError = touched && !newDue ? "새로 안내받은 날짜를 입력해 주세요." : undefined;

  function submit(e: FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (step === "discover") {
      if (!due || amountError || !requested) return;
      run(() => refundApi.confirm(refund.refund_id, { terms_version: refund.terms_version, request_confirmed: true, due_on: due, amount: amountValue, remind_on_due: remind }),
        (r) => r.remind_on_due ? `환불 약속으로 등록했어요. ${dueLabel(r.due_on)} 다음 날 수령 여부를 여쭤볼게요.` : "환불 약속으로 등록했어요. 예정일 알림은 보내지 않아요.");
    } else if (step === "receipt") {
      if (gotValue == null || !on) return;
      run(() => refundApi.receipt(refund.refund_id, { receipt_version: refund.receipt_version, amount: gotValue, on, kind, evidence_name: evidence }),
        (r) => r.status === "completed" ? "수령을 기록했어요. 환불 약속을 마쳤어요."
          : r.reasons.includes("receipt_unverified") ? "받은 기록을 남겼어요. 증빙을 올리기 전에는 받은 금액에 더하지 않아요."
            : r.amount == null ? "받은 기록을 남겼어요. 업체가 안내한 금액을 몰라 완료로 바꾸지 않았어요."
              : `수령을 기록했어요. 남은 금액은 ${amountLabel(r.remaining)}이에요.`);
    } else if (step === "changed") {
      if (!newDue) return;
      run(() => refundApi.answer(refund.refund_id, { terms_version: refund.terms_version, answer: "due_changed", new_due_on: newDue, ...(replyBody.trim() ? { reply_body: replyBody.trim() } : {}) }),
        (r) => `새 기한 ${dueLabel(r.due_on)}로 바꿨어요. 이전 기한의 알림은 쓰지 않아요.`);
    }
  }

  function notYet() {
    run(() => refundApi.answer(refund.refund_id, { terms_version: refund.terms_version, answer: "not_yet" }),
      () => "아직 받지 못했다고 기록했어요. 업체에 보내는 문의는 직접 해 주세요.");
  }

  const back = (to: SheetStep) => <Button variant="outline" disabled={pending} onClick={() => go(to)}>이전으로</Button>;
  const later = <Button variant="outline" disabled={pending} onClick={onClose}>나중에 할게요</Button>;
  const submitButton = (label: string, busy: string, disabled = false) =>
    <Button type="submit" form={formId} disabled={pending || disabled}>{pending ? busy : label}</Button>;

  const footer = step === "discover" ? <>{later}{submitButton("약속으로 등록하기", "등록하는 중…", !requested)}</>
    : step === "receipt" ? <>{cameFromCheck ? back("check") : later}{submitButton("수령 기록하기", "기록하는 중…")}</>
      : step === "changed" ? <>{back("check")}{submitButton("새 기한으로 바꾸기", "바꾸는 중…")}</>
        : <Button variant="outline" disabled={pending} onClick={onClose}>나중에 할게요</Button>;

  const latestReply = refund.replies.find((r) => r.reply_id === cand?.reply_id) ?? refund.replies[refund.replies.length - 1];
  const reasons = holdReasons(refund);

  return <Sheet open={!!step} title={step ? TITLE[step] : ""} onClose={() => { if (!pending) onClose(); }} footer={footer}>
    <div ref={body} tabIndex={-1} className="refund-form">
      <p className="sj-sr" aria-live="polite">{step ? TITLE[step] : ""}</p>
      {error && <Banner title={error} />}

      {step === "discover" && <form id={formId} onSubmit={submit} noValidate className="refund-form">
        {latestReply && <QuotedReply reply={latestReply} />}
        {refund.decision === "HOLD" && reasons.length > 0 && <Banner title="확인이 더 필요해요">{reasons.join(" ")}</Banner>}
        <div>
          <TextField type="date" label="업체가 안내한 날짜" value={due} onChange={(e) => setDue(e.target.value)} disabled={pending} required error={dueError} />
          <p className="sj-caption refund-hint">{cand?.due_on && cand.due_on === due && cand.due_basis === "relative_resolved" && latestReply?.due_quote
            ? `‘${latestReply.due_quote}’를 답변 날짜(${formatDate(latestReply.message_date)}) 기준으로 계산한 날짜예요. 다르면 고쳐 주세요.`
            : cand?.due_on ? "답변에서 찾은 날짜와 달라요. 업체가 안내한 날짜가 맞는지 다시 봐 주세요."
              : "답변에 정확한 날짜가 없어요. 업체에 물어 받은 날짜가 있으면 입력해 주세요."}</p>
        </div>
        <div>
          <TextField label="업체가 안내한 금액 (선택)" inputMode="numeric" placeholder="확인 필요" value={amount} onChange={(e) => setAmount(e.target.value)} disabled={pending} error={amountError} />
          <p className="sj-caption refund-hint">{conflict && cand?.amount
            ? `업체가 말한 금액은 ${formatMoney(cand.amount)}, 계약 기준 미사용 금액은 ${amountLabel(refund.unused_value)}(단순 환산)이에요. 기준이 달라 어느 쪽도 미리 넣지 않았어요. 업체에 확인한 금액을 적어 주세요.`
            : "답변에 금액이 없으면 비워 두세요. ‘확인 필요’로 두고, 금액을 모르면 완료로 바꾸지 않아요."}</p>
        </div>
        {!refund.request_confirmed && <Check checked={requested} onChange={setRequested} disabled={pending}
          label="업체에 직접 환불을 요청했어요" hint="모의 발송함에 저장한 것만으로는 요청한 것으로 보지 않아요. 직접 요청했을 때만 체크해 주세요." />}
        <Check checked={remind} onChange={setRemind} disabled={pending}
          label="예정일에 확인할게요" hint="업체가 안내한 날짜 다음 날 한 번 수령 여부를 여쭤봐요. 답이 없으면 같은 기한으로 다시 알리지 않아요." />
      </form>}

      {step === "check" && <div className="refund-form">
        <p>{refund.business_name}이 안내한 날짜는 <b>{dueLabel(refund.due_on)}</b>이었어요. 수령 여부를 확인해 주세요.</p>
        <div className="refund-answers" role="group" aria-label="수령 여부">
          <Button block disabled={pending} onClick={() => go("receipt")}>받았어요</Button>
          <Button block variant="outline" disabled={pending} onClick={notYet}>{pending ? "기록하는 중…" : "아직이에요"}</Button>
          <Button block variant="outline" disabled={pending} onClick={() => go("changed")}>기한이 바뀌었어요</Button>
        </div>
        <p className="sj-caption">‘아직이에요’를 고르면 업체에 보낼 확인 문의를 준비할 수 있어요. 약속씨가 대신 보내지 않아요.</p>
      </div>}

      {step === "receipt" && <form id={formId} onSubmit={submit} noValidate className="refund-form">
        <fieldset className="refund-choice">
          <legend>얼마나 받으셨나요?</legend>
          {([["full", "전액 받았어요"], ["partial", "일부만 받았어요"]] as const).map(([value, label]) =>
            <label key={value}><input type="radio" name={`${formId}-kind`} value={value} checked={kind === value} disabled={pending}
              onChange={() => { setKind(value); setGot(value === "full" && refund.remaining ? String(refund.remaining) : ""); }} />{label}</label>)}
        </fieldset>
        <div>
          <TextField label="받은 금액 (원)" inputMode="numeric" value={got} onChange={(e) => setGot(e.target.value)} disabled={pending} required error={gotError} />
          <p className="sj-caption refund-hint">{refund.amount != null
            ? `업체가 안내한 금액 ${formatMoney(refund.amount)} · 지금까지 증빙 확인 ${formatMoney(refund.confirmed_received)} · 남은 금액 ${amountLabel(refund.remaining)}`
            : "업체가 안내한 금액은 확인 필요예요. 통장·카드 내역에 찍힌 금액 그대로 적어 주세요."}</p>
        </div>
        <TextField type="date" label="받은 날짜" value={on} max={refund.as_of} onChange={(e) => setOn(e.target.value)} disabled={pending} required />
        {evidence ? <div className="refund-file">
          <span><span className="sj-caption">올린 증빙</span><br /><b>{evidence}</b></span>
          <Button variant="text" size="sm" disabled={pending} onClick={() => setEvidence(null)}>증빙 빼기</Button>
        </div> : <Upload title="입금·취소 내역을 올려 주세요" hint="캡처나 PDF 한 장이면 충분해요."
          notice="파일 이름만 기록해요. 증빙이 없으면 받은 금액에 더하지 않아요." onFiles={(files) => setEvidence(files[0]?.name ?? null)} />}
      </form>}

      {step === "changed" && <form id={formId} onSubmit={submit} noValidate className="refund-form">
        <p>지금 기한은 <b>{dueLabel(refund.due_on)}</b>이에요. 바뀐 날짜를 알려 주시면 이전 날짜는 줄을 그어 남겨 둘게요.</p>
        <TextField type="date" label="새로 안내받은 날짜" value={newDue} min={refund.as_of} onChange={(e) => setNewDue(e.target.value)} disabled={pending} required error={newDueError} />
        <TextArea label="업체가 보낸 새 안내 (선택)" placeholder="받은 문자나 메시지를 그대로 붙여 넣어 주세요." value={replyBody} maxLength={2000} onChange={(e) => setReplyBody(e.target.value)} disabled={pending} />
        <Callout>이전 기한으로 잡혀 있던 알림은 쓰지 않아요. 새 기한 다음 날 한 번 여쭤볼게요.</Callout>
      </form>}
    </div>
  </Sheet>;
}
