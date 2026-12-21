"use client";
// H9 환불 받았는지 확인 + A12 다음 행동 + A13 카드 할부 항변 안내 (v1.5 · S17).
// GET·PUT /api/cases/{id}/refund-plan, POST /api/cases/{id}/refund-check (받았어요/일부/못 받았어요/나중에),
// POST /api/cases/{id}/re-request (다시 요청서 초안만 만들어요 — 보내는 건 사건 화면에서 직접 모의 발송).
import Link from "next/link";
import { useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { Failed, Loading, useAction, useServer } from "@/components/td/state";
import { Chip, Guard, Hdr, Kv, man } from "@/components/td/ui";
import { api, ApiError, errorMessage, getCase, v15, wave, type RefundCheck, type RefundReply } from "@/lib/api";
import { NOT_ADDITIVE_NOTE, REPLY_LABEL, latestSuccessor, newRequestId, partialProblem, refundAmounts, refundViewFor } from "@/lib/refund";
import type { Case, Pass } from "@/lib/types";

type Data = { c: Case | null; plan: RefundCheck | null; pass?: Pass; successor: string | null };

export function RefundScreen({ id }: { id: string }) {
  const { data, setData, error, reload } = useServer<Data>(async (signal) => {
    const [c, plan, passes, cases] = await Promise.all([
      getCase(id, signal),
      // 사건이 없으면 getCase가 404로 알려 줘요. 여기 404는 "예정일을 아직 안 적음"이에요.
      wave.refundPlan(id, signal).catch((e) => { if (e instanceof ApiError && e.status === 404) return null; throw e; }),
      api.passes(signal).catch(() => [] as Pass[]),
      // 정정 공지로 대체됐는지 보려고 사건 목록도 읽어요. 못 읽으면 대체 여부만 모르는 채로 보여요.
      v15.cases(signal).catch(() => [] as Case[]),
    ]);
    return { c, plan, pass: passes.find((p) => p.pass_id === c?.pass_id), successor: latestSuccessor(id, cases) };
  });
  const { busy, run } = useAction();
  const [msg, setMsg] = useState("");
  const [fail, setFail] = useState("");
  const [date, setDate] = useState("");
  const [amount, setAmount] = useState("");
  const [picked, setPicked] = useState<"partial" | "received" | null>(null);
  const [draftReady, setDraftReady] = useState(false);
  const [open, setOpen] = useState<string | null>(null);

  async function refresh() {
    const plan = await wave.refundPlan(id).catch(() => data?.plan ?? null);
    setData((d) => d && { ...d, plan });
  }
  const act = (key: string, job: () => Promise<string>) => { setMsg(""); setFail(""); return run(key, async () => {
    try { setMsg(await job()); } catch (e) {
      setFail(errorMessage(e));
      if (e instanceof ApiError && e.status === 409) await refresh(); // 서버 상태가 바뀌었으면 최신으로
    }
  }); };
  // 한 번 기록하는 동안은 같은 요청 id(두 번 눌러도 한 번), 기록이 끝나면 새 id(같은 금액의 다음 입금도 따로 셈)
  const requestId = useRef(newRequestId());
  const answer = (reply: RefundReply) => act(reply, async () => {
    const n = reply === "partial" ? Number(amount.replace(/[^\d]/g, "")) : undefined;
    await wave.answerRefund(id, reply, n, requestId.current);
    requestId.current = newRequestId();
    await refresh();
    setPicked(null); setAmount("");
    return reply === "received" ? "다 받은 걸로 기록했어요. 이 약속은 해결됐어요."
      : reply === "partial" ? "받은 금액을 기록했어요. 남은 금액은 계속 챙길게요."
      : reply === "not_received" ? "아직 못 받은 걸로 기록했어요. 아래에서 다음 행동을 골라 주세요."
      : "3일 뒤에 다시 여쭤볼게요.";
  });
  const replan = () => act("plan", async () => {
    const plan = await wave.saveRefundPlan(id, date);
    setData((d) => d && { ...d, plan }); setDate("");
    return `환불 예정일을 ${plan.expected_refund_on.replaceAll("-", ".")}로 적었어요. 그날이 지나면 여쭤볼게요.`;
  });
  const reRequest = () => act("re", async () => {
    try { await wave.reRequest(id); } catch (e) { if (!(e instanceof ApiError && e.data.error === "pending_draft")) throw e; }
    setDraftReady(true);
    return "날짜만 오늘로 바꾼 요청서 초안을 준비했어요. 사건 화면에서 확인하고 직접 모의 발송해 주세요.";
  });

  const shell = (body: React.ReactNode) => <ProductShell current="/" back={`/cases/${encodeURIComponent(id)}`} title="환불 확인">{body}</ProductShell>;
  if (error) return shell(<Failed message={error} onRetry={reload} />);
  if (!data) return shell(<Loading>환불 확인을 불러오고 있어요.</Loading>);
  if (!data.c) return shell(<><Loading>사건을 아직 확인하고 있어요.</Loading><button type="button" className="btn ghost sm mt-12" onClick={reload}>다시 불러오기</button></>);
  const c = data.c, plan = data.plan, v = refundViewFor(plan, data.successor);
  const name = data.pass ? `${data.pass.business.name} ${data.pass.business.branch ?? ""}`.trim() : "이 이용권";
  if (c.decision !== "ACTION" && !plan) return shell(<>
    <Hdr face="E14" eyebrow="환불 확인" title="이 사건은 환불을 챙기지 않아요" sub="요청서를 준비한 사건에서만 환불 예정일을 적을 수 있어요." sm />
    <Link className="btn sec mt-16" href={`/cases/${encodeURIComponent(id)}`}>사건으로 돌아가기</Link>
  </>);
  // #68 계약: 일부 수령 뒤에는 남은 금액(remaining_amount)까지만 '이번에 받은 금액'으로 적을 수 있어요.
  const partialLimit = plan?.remaining_amount ?? plan?.expected_refund_amount ?? null;
  const problem = picked === "partial" ? partialProblem(amount, partialLimit) : null;
  const steps = v.stage === "not_received" || v.stage === "partial" ? plan?.next_steps_detail ?? [] : [];
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });

  return shell(<>
    <Hdr face={v.resolved ? "E22" : v.stage === "asking" ? "E16" : "E07"} eyebrow={`환불 확인 · ${name}`} title={v.stage === "asking" ? "환불 받으셨나요?" : v.title} sub={v.sub} sm />
    {msg && <Guard icon="check">{msg}</Guard>}
    {fail && <div className="td-err mt-12" role="alert">{fail}</div>}
    {data.successor && <Link className="btn pri sm mt-12" href={`/cases/${encodeURIComponent(data.successor)}/refund`}>최신 사건의 환불 확인으로</Link>}

    <div className={`card mt-16 ${v.tone === "amber" ? "amber" : v.tone === "coral" ? "coral" : v.tone === "forest" ? "mint" : ""}`}>
      <div className="row" style={{ gap: 6 }}>
        <Chip tone={v.tone === "line" ? "line" : v.tone}>{v.resolved ? "해결 완료" : v.stage === "superseded" ? "정정으로 대체됨" : v.stage === "partial" ? "일부만 받음 · 진행 중" : v.stage === "none" ? "예정일 없음" : "진행 중"}</Chip>
        {plan && <Chip tone="line">예정일 {plan.expected_refund_on.replaceAll("-", ".")}</Chip>}
      </div>
      {plan && <div className="mt-12">
        {/* 금액은 서버 값 그대로. 화면에서 더하거나 빼지 않아요 (lib/refund.ts refundAmounts). */}
        {refundAmounts(plan).map((r) => <Kv key={r.key} k={r.label} v={typeof r.value === "number" ? man(r.value) : r.value}
          icon={r.key === "received" ? "receive" : r.key === "remaining" ? "clock" : r.key === "next_due" ? "cal" : "coins"} small={r.small} />)}
      </div>}
      {plan?.installment_dispute && <p className="help mt-8">{NOT_ADDITIVE_NOTE}</p>}
    </div>

    {v.canAnswer && <>
      <p className="cap" style={{ fontWeight: 700, margin: "20px 4px 8px" }}>{v.stage === "asking" ? "받으셨나요?" : "그 뒤로 바뀐 게 있나요?"}</p>
      <div>
        {(["received", "partial", "not_received", "later"] as const).filter((r) => r === "partial" || r !== plan?.status).map((r) =>
          <button key={r} type="button" className="choice" aria-pressed={picked === r} disabled={!!busy}
            onClick={() => r === "received" || r === "partial" ? setPicked(picked === r ? null : r) : answer(r)}>
            <span><b>{busy === r ? "기록하는 중…" : REPLY_LABEL[r]}</b>
              <span>{r === "received" ? "해결로 닫고 이후 소식은 조용히 넘겨요" : r === "partial" ? "받은 금액을 적고 남은 금액을 계속 챙겨요" : r === "not_received" ? "다시 요청 → 카드사 할부 항변 → 1372 순서로 안내해요" : "확인 안 된 건 못 받은 게 아니에요. 3일 뒤 다시 물어요"}</span></span>
          </button>)}
      </div>
      {picked === "partial" && <div className="card tight mt-12">
        <div className="field"><label htmlFor="amt">이번에 받은 금액</label>
          <input id="amt" className="inp num" inputMode="numeric" placeholder="예: 300,000" value={amount} disabled={!!busy} onChange={(e) => setAmount(e.target.value)} /></div>
        {plan?.history.some((h) => h.response === "partial") && <p className="help mt-8">지난번에 받은 금액은 빼고, 이번에 새로 들어온 금액만 적어 주세요.</p>}
        {amount && problem && <p className="help err mt-8" role="alert">{problem}</p>}
        <button type="button" className="btn pri sm mt-12" disabled={!!busy || !!problem} onClick={() => answer("partial")}>{busy === "partial" ? "기록하는 중…" : "일부 받은 금액 기록"}</button>
      </div>}
      {picked === "received" && <div className="card tight mt-12">
        <p className="p">다 받았다고 기록하면 {name} 약속은 해결로 닫히고, 이후 같은 소식은 알리지 않아요. 되돌릴 수 없어요.</p>
        <button type="button" className="btn pri sm mt-12" disabled={!!busy} onClick={() => answer("received")}>{busy === "received" ? "기록하는 중…" : "네, 다 받았다고 기록"}</button>
      </div>}
    </>}

    {steps.length > 0 && <>
      <p className="cap" style={{ fontWeight: 700, margin: "24px 4px 8px" }}>다음 행동</p>
      <div className="set">{steps.map((s) => <div key={s.step} className="sr2" style={{ alignItems: "flex-start", flexDirection: "column" }}>
        <span className="tx" style={{ width: "100%" }}><b>{s.step}. {s.title}</b><span>{s.detail}</span></span>
        {s.kind === "re_request" ? (draftReady
          ? <Link className="btn xs pri" href={`/cases/${encodeURIComponent(id)}`}>사건에서 요청서 확인</Link>
          : <button type="button" className="btn xs sec" disabled={!!busy || !s.available} onClick={reRequest}>{busy === "re" ? "준비하는 중…" : s.action}</button>)
          : <button type="button" className="btn xs sec" aria-expanded={open === s.kind} onClick={() => setOpen(open === s.kind ? null : s.kind)}>{s.action}</button>}
        {open === s.kind && s.kind === "card_installment" && <div className="guard amber" style={{ width: "100%" }}><div>
          카드 할부로 결제했고 가게가 약속을 지키지 않으면, 카드사에 남은 할부금 청구를 멈춰 달라고(할부 항변) 요청할 수 있어요.
          {plan?.installment_dispute && <> 남은 할부 {plan.installment_dispute.remaining_count}회 · {man(plan.installment_dispute.remaining_amount)}{plan.installment_dispute.next_billing_on ? ` · 다음 청구 ${plan.installment_dispute.next_billing_on.replaceAll("-", ".")}` : ""}.</>}
          {" "}{NOT_ADDITIVE_NOTE} 카드사에는 직접 연락해 주세요. 저는 대신 연락하지 않아요.</div></div>}
        {open === s.kind && s.kind === "consumer_agency" && <div className="guard" style={{ width: "100%" }}><div>
          1372 소비자상담센터에서 상담을 받을 수 있어요. 계약서·결제 내역·가게와 주고받은 기록을 준비하면 좋아요. 상담 신청은 직접 해 주세요.</div></div>}
      </div>)}</div>
    </>}

    {v.canReplan && <>
      <p className="cap" style={{ fontWeight: 700, margin: "24px 4px 8px" }}>{!plan ? "환불 예정일 적기" : v.stage === "not_received" || v.stage === "partial" ? "가게가 새 예정일을 알려 줬나요?" : "예정일 고치기"}</p>
      <div className="card tight">
        <div className="field"><label htmlFor="due">가게가 약속한 환불 날짜</label>
          <input id="due" type="date" className="inp" value={date} disabled={!!busy} onChange={(e) => setDate(e.target.value)} />
          <p className="help">{date && date <= today ? "오늘이나 지난 날짜면 다음 점검 때 바로 여쭤봐요." : "그날이 지나면 받았는지 앱 안에서 여쭤봐요."}</p></div>
        <button type="button" className="btn pri sm mt-12" disabled={!!busy || !date} onClick={replan}>{busy === "plan" ? "적는 중…" : plan ? "새 예정일로 다시 챙기기" : "예정일 적기"}</button>
      </div>
    </>}

    {!!plan?.history.length && <>
      <p className="cap" style={{ fontWeight: 700, margin: "24px 4px 8px" }}>지난 답</p>
      <ul className="tl">{[...plan.history].reverse().map((h, i) => <li key={i}><span className={`dot ${h.response === "received" ? "done" : "hold"}`} /><div>
        <b>{REPLY_LABEL[h.response]}{h.received_amount != null ? ` · ${h.response === "partial" ? "이번에 받은 금액" : "받은 금액"} ${man(h.received_amount)}` : ""}{h.received_total != null ? ` · 누적 ${man(h.received_total)}` : ""}{h.response !== "received" && h.remaining_amount != null ? ` · 남은 ${man(h.remaining_amount)}` : ""}</b>
        <span>{new Date(h.at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}{h.expected_refund_on ? ` · 예정일 ${h.expected_refund_on.replaceAll("-", ".")}` : ""}</span></div></li>)}</ul>
    </>}

    <Guard>계좌는 보지 않아요. 확인되지 않은 건 받지 못한 것과 달라요. 가게·카드사 연락과 제출은 직접 해 주세요.</Guard>
    <Link className="btn text mt-8" href={`/cases/${encodeURIComponent(id)}`}>사건 상세로 돌아가기</Link>
  </>);
}
