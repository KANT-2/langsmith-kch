"use client";
// A3p 이용권 상세. 남은 횟수와 기간을 먼저, 금액은 성격별로 나눠 보여요 (UX 지시서 6쪽).
// 계약·결제·이용 기록은 /api/passes, 이 이용권의 판단 기록은 /api/cases, 이용 기록 추가는 POST /api/passes/{id}/usage.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ActionDeadlines } from "@/components/action-deadlines";
import { ContractReview } from "@/components/contract-review";
import { EvidencePanel } from "@/components/evidence-panel";
import { PreventionPanel } from "@/components/prevention-panel";
import { RecommendationFeedback } from "@/components/recommendation-feedback";
import { ContractVersions } from "@/components/contract-versions";
import { OcrRecordPanel } from "@/components/ocr-record";
import { PassClauses } from "@/components/pass-clauses";
import { PassOptions } from "@/components/pass-options";
import { PlaceFinder } from "@/components/place-finder";
import { ProductShell } from "@/components/product-shell";
import { SourceClaims } from "@/components/source-claims";
import { UsagePace } from "@/components/usage-pace";
import { Fold, Lead, RowLink, State } from "@/components/td/flow";
import { CtaSkeleton, PassSkeleton } from "@/components/td/skeleton";
import { Amount, UsageProgress } from "@/components/td/progress";
import { daysUntil, won } from "@/components/td/promise-card";
import { Kv } from "@/components/td/ui";
import { Button, Sheet } from "@/components/ui";
import { api, errorMessage, v15, wave } from "@/lib/api";
import { DECISION_LABEL, REFUND_UNDECIDED, UNUSED_LABEL, formatDate, manWon } from "@/lib/copy";
import { closingChip, closingOf, todayLine } from "@/lib/closing";
import { passCta } from "@/lib/pass-cta";
import { placeOf } from "@/lib/today";
import type { Case, Pass } from "@/lib/types";
import { DateField } from "@/components/ui/fields";

const kst = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });

export function PassDetail({ id }: { id: string }) {
  const [data, setData] = useState<{ pass?: Pass; cases: Case[]; today: string } | null>(null);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [adding, setAdding] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([api.passes(abort.signal), v15.cases(abort.signal)])
      .then(([passes, cases]) => { if (!abort.signal.aborted) { setError(""); setData({ pass: passes.find(p => p.pass_id === id), cases: cases.filter(c => c.pass_id === id), today: kst() }); } })
      .catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, [id, reload]);
  const p = data?.pass;
  const shell = (body: React.ReactNode, cta?: React.ReactNode) => <ProductShell current="/passes" back="/passes" title={p ? placeOf(p) : "이용권 상세"} cta={cta}>{body}</ProductShell>;
  if (error) return shell(<State face="E14" title="이용권을 불러오지 못했어요" alert action={<button type="button" className="btn pri" onClick={() => setReload(n => n + 1)}>다시 불러오기</button>}>{error}</State>);
  if (!data) return shell(<PassSkeleton />, <CtaSkeleton />);
  if (!p) return shell(<State face="E14" title="이 이용권을 찾지 못했어요" action={<Link className="btn pri" href="/passes">내 약속으로 가기</Link>}>지웠거나 다른 계정의 이용권일 수 있어요.</State>);
  const total = p.contract.total_sessions, used = p.usage.used_sessions ?? null;
  const left = total != null && used != null ? total - used : null;
  const unit = total && p.contract.price ? p.contract.price / total : null;
  const inst = p.payment.installment, instLeft = inst ? inst.months - inst.paid_count : 0;
  const latest = data.cases.filter(c => !data.cases.some(o => o.supersedes_case_id === c.case_id));
  const closure = data.cases.some(c => c.classification?.notice_type === "closure"), hold = latest.some(c => c.decision === "HOLD");
  const closing = closingOf(data.cases);
  const cta = passCta(latest, closure, left), days = daysUntil(p.contract.expires_on);
  const add = <button type="button" className={`btn ${cta ? "text" : "pri"}`} disabled={left === 0} onClick={() => { setMsg(""); setAdding(true); }}>다녀온 횟수 적기</button>;

  return shell(<>
    <Lead chip={closure ? closingChip(closing, data.today) : hold ? "아직 확인 중" : left === 0 ? "다 썼어요" : "이용 중"} tone={closure ? "coral" : hold ? "amber" : "forest"} title={<Amount value={left} unit="회 남음" />}>
      {p.contract.product_name}<br />{todayLine(data.today, closing)}</Lead>
    <UsageProgress used={used} total={total} right={days == null ? "만료일 확인 필요" : days < 0 ? "이용 기간이 지났어요" : days < 14 ? <>만료까지 <b>{days}일</b></> : <>만료까지 <b>{Math.floor(days / 7)}주</b></>} />
    {msg && <p className="guard mt-16" role="status">{msg}</p>}
    <div className="mt-20">
      <Kv k="마지막 이용" v={p.usage.last_used_on ? formatDate(p.usage.last_used_on) : "기록 없음"} />
      <Kv k={UNUSED_LABEL} v={left != null && unit != null ? `${manWon(Math.round(left * unit))}어치` : "확인 필요"} small={left != null ? `안 쓴 수업 ${left}회 · 단순 환산` : "단순 환산"} />
      {inst && <Kv k="남은 할부" v={instLeft ? `${instLeft}회 · ${won(Math.round(p.payment.amount / inst.months * instLeft))}` : "모두 냈어요"} small={instLeft && inst.next_billing_on ? `다음 청구 ${formatDate(inst.next_billing_on)} · 할부 ${inst.paid_count + 1}회차` : undefined} />}
      <Kv k="결제" v={won(p.payment.amount)} small={inst ? `카드 ${inst.months}개월 할부` : "일시 납부"} />
      <Kv k="돌려받을 돈" v="아직 몰라요" small={REFUND_UNDECIDED} />
      <Kv k="보증보험" v={p.contract.prepayment_guarantee === "not_stated" ? "계약서에 없음" : p.contract.prepayment_guarantee === "stated" ? "가입 문구 있음" : p.contract.prepayment_guarantee === "verified" ? "가입 확인됨" : "확인 필요"} />
    </div>
    <div className="folds">
      <UsagePace p={p} today={data.today} closing={closing} />
      {left ? <PassOptions p={p} left={left} today={data.today} closing={closing} /> : null}
      <ActionDeadlines passId={p.pass_id} expiresOn={p.contract.expires_on ?? null} />
      <ContractReview passId={p.pass_id} />
      <PreventionPanel passId={p.pass_id} />
      <EvidencePanel passId={p.pass_id} />
      <SourceClaims passId={p.pass_id} />
      <PassClauses passId={p.pass_id} />
      <OcrRecordPanel passId={p.pass_id} />
      <ContractVersions passId={p.pass_id} />
      <RecommendationFeedback passId={p.pass_id} />
      <PlaceFinder name={p.business.name} branch={p.business.branch} />
      <Fold title="이 약속의 기록" sub={data.cases.length ? `${data.cases.length}건` : "아직 없어요"}>
        {data.cases.length ? data.cases.slice().reverse().map(c => <RowLink key={c.case_id} href={`/cases/${encodeURIComponent(c.case_id)}`} title={c.summary} sub={`${formatDate(c.created_at)} · ${DECISION_LABEL[c.decision]}`} />)
          : <p className="sub">이 이용권으로 확인한 소식이 아직 없어요.</p>}
      </Fold>
    </div>
    <div className="mt-16">
      <RowLink href={`/notices/new?pass=${encodeURIComponent(p.pass_id)}`} title="센터에서 문자 왔나요?" sub="받은 문자나 공지를 넣으면 할 일이 생겼는지 봐 드려요" />
      <RowLink href={`/agent?pass=${encodeURIComponent(p.pass_id)}`} title="떼돈에게 물어보기" sub="이 이용권 이야기를 바로 이어서 해요" />
      <RowLink href={`/passes/${encodeURIComponent(p.pass_id)}/edit`} title="이용권 정보 고치기" />
    </div>
    {adding && <UsageSheet p={p} today={data.today} onClose={() => setAdding(false)} onSaved={(np, n) => { setAdding(false); setData({ ...data, pass: np }); setMsg(`${n}회 이용을 기록했어요.${np.contract.total_sessions == null ? "" : ` 이제 ${np.contract.total_sessions - (np.usage.used_sessions ?? 0)}회 남았어요.`}`); }} />}
  </>, <>{cta && <Link className="btn pri" href={`/cases/${encodeURIComponent(cta.caseId)}`}>{cta.label}</Link>}{add}</>);
}

function UsageSheet({ p, today, onClose, onSaved }: { p: Pass; today: string; onClose: () => void; onSaved: (p: Pass, n: number) => void }) {
  const [n, setN] = useState(1);
  const [on, setOn] = useState(today);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const lock = useRef(false);
  const used = p.usage.used_sessions ?? 0, max = Math.max(1, (p.contract.total_sessions ?? 99) - used);
  async function save() {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError("");
    try {
      // 다른 화면에서 이미 기록했으면 덮어쓰지 않아요.
      const now = await wave.pass(p.pass_id);
      if ((now.usage.used_sessions ?? 0) !== used) { setError(`내용이 바뀌었어요. 지금은 ${now.usage.used_sessions}회 사용으로 적혀 있어요. 닫고 다시 확인해 주세요.`); return; }
      onSaved(await wave.recordUsage(p.pass_id, used + n, on), n);
    } catch (e) { setError(errorMessage(e)); } finally { lock.current = false; setBusy(false); }
  }
  return <Sheet open title="다녀온 횟수 적기" onClose={() => { if (!busy) onClose(); }}
    footer={<><Button variant="outline" disabled={busy} onClick={onClose}>닫기</Button><Button disabled={busy || !on || on > today} onClick={save}>{busy ? "저장 중…" : "기록 저장"}</Button></>}>
    <div className="td">
      <div className="field"><label htmlFor="u-n">이용한 횟수</label>
        <div className="stepper"><button type="button" aria-label="한 번 줄이기" disabled={busy || n <= 1} onClick={() => setN(n - 1)}>−</button>
          <output id="u-n" className="num" aria-live="polite">{n}회</output><button type="button" aria-label="한 번 늘리기" disabled={busy || n >= max} onClick={() => setN(n + 1)}>+</button></div></div>
      <DateField id="u-on" className="mt-16" label="이용한 날" value={on} max={today} disabled={busy} onChange={setOn} />
      <p className="sub mt-12">저장하면 {used}회 사용에서 {used + n}회 사용으로 바뀌어요.</p>
      {error && <div className="td-err mt-12" role="alert">{error}</div>}
    </div>
  </Sheet>;
}
