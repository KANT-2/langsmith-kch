"use client";
// A3l 빌려준 돈 상세 + A5 받은 돈 기록 (v1.5). /api/loans/{id} 조회, 상환 기록은 POST /repayments, 알림은 PUT /preference.
// 상대가 보낸 말·목표·말 꺼낼 문구 승인은 components/loan-talk.tsx (1222).
import { useEffect, useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { dLabel, daysUntil } from "@/components/td/promise-card";
import { LoanGoal } from "@/components/loan-goal";
import { LoanTalk } from "@/components/loan-talk";
import { LoanRelation } from "@/components/loan-relation";
import { Chip, Dec, Guard, Kv, Peek, SecT, man } from "@/components/td/ui";
import { errorMessage, v15, type LoanView } from "@/lib/api";
import { TONES } from "@/lib/settings";

const REMIND = { d3: "3일 전", d0: "당일", off: "끔" } as const;

export function LoanDetail({ id }: { id: string }) {
  const [v, setV] = useState<LoanView | null>(null);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [amount, setAmount] = useState("");
  const [evidence, setEvidence] = useState("");
  const [on, setOn] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const lock = useRef(false);
  useEffect(() => {
    const abort = new AbortController();
    v15.loan(id, abort.signal).then((x) => { if (!abort.signal.aborted) { setV(x); setOn((old) => old || new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" })); } }).catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, [id, reload]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError(""); setMsg("");
    try { await fn(); setMsg(ok); setAmount(""); setEvidence(""); setReload((n) => n + 1); }
    catch (e) { setError(errorMessage(e)); }
    finally { lock.current = false; setBusy(false); }
  }
  const shell = (body: React.ReactNode) => <ProductShell current="/passes" back="/passes" title="빌려준 돈 상세">{body}</ProductShell>;
  if (!v) return shell(error ? <div className="td-err" role="alert">{error}</div> : <p className="sub" role="status">약속을 불러오고 있어요.</p>);
  const L = v.loan, d = daysUntil(L.due_on);
  const got = L.principal != null && v.balance != null ? L.principal - v.balance : 0;
  const done = L.status === "completed";
  const won = Number(amount.replace(/\D/g, "")) || 0;
  return shell(<>
    <div className="peek-wrap" style={{ marginTop: 58 }}><div className="card mint-soft with-peek"><Peek k={done ? "E22" : "E04"} pos="tr" />
      <div className="row" style={{ gap: 6 }}>{done ? <Chip tone="forest">완료</Chip> : <Chip tone="coral">{dLabel(d)}</Chip>}<Chip tone="line">{L.role === "lender" ? "빌려준 돈" : "빌린 돈"}</Chip></div>
      <h2 className="h-lg mt-12">{L.counterparty_ref}에게 {L.role === "lender" ? "빌려준" : "빌린"} 돈</h2>
      <div className="big num mt-8">{man(v.balance)}<small>남음</small></div>
      {L.principal ? <div className="bar mt-12"><i style={{ width: `${got / L.principal * 100}%` }} /></div> : null}
      <p className="cap mt-8">{man(L.principal)} 중 {man(got)} 받음 · 증빙 확인된 원금만 빼요</p></div></div>
    {msg && <Guard icon="check">{msg}</Guard>}
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <div className="card mt-16">
      <Kv k="상환일" v={L.due_on?.replaceAll("-", ".") ?? "미확인"} icon="cal" />
      <Kv k="받은 기록" v={`${L.repayments.length}건`} icon="receive" small={man(got)} />
      <Kv k="약속 버전" v={`v${L.terms_version}`} icon="file" small={L.interest.basis_ref ?? undefined} />
      <Kv k="알림" v={v.preference.reminder ? REMIND[v.preference.reminder] : "미설정"} icon="bell" />
    </div>
    {!done && <div className="seg mt-12" role="group" aria-label="상환 알림">
      {(["d3", "d0", "off"] as const).map((r) => <button key={r} type="button" disabled={busy} aria-pressed={v.preference.reminder === r}
        onClick={() => run(() => v15.preference(L.loan_id, r, v.preference.tone, v.preference.version), `알림을 ${REMIND[r]}(으)로 바꿨어요.`)}>{REMIND[r]}</button>)}
    </div>}
    {!done && v.preference.reminder && <div className="seg mt-8" role="group" aria-label="이 약속 말투">
      {TONES.map((t) => <button key={t.value} type="button" disabled={busy} aria-pressed={v.preference.tone === t.value}
        onClick={() => run(() => v15.preference(L.loan_id, v.preference.reminder!, t.value, v.preference.version), `말투를 '${t.label}'로 바꿨어요.`)}>{t.label}</button>)}
    </div>}
    <SecT title="도장판" />
    <div className="stamps">{[...L.repayments.map((r) => r.amount), ...Array(Math.max(0, 4 - L.repayments.length)).fill(0)].slice(0, Math.max(4, L.repayments.length))
      .map((a, i) => <span key={i} className={`stamp ${a ? "on" : ""}`}>{a ? man(a).replace(" 원", "") : ""}</span>)}</div>
    {!done && L.status === "active" && <>
      <SecT title="받은 돈 기록" />
      <div className="field"><label htmlFor="rcv">받은 금액</label><input id="rcv" className="inp num" inputMode="numeric" value={amount} placeholder="예: 300,000" onChange={(e) => setAmount(e.target.value)} disabled={busy} /></div>
      <div className="opts c4 mt-12">{[100000, 300000, 500000].map((x) => <button key={x} type="button" className="opt" style={{ minHeight: 48 }} aria-pressed={won === x} onClick={() => setAmount(x.toLocaleString("ko-KR"))}>{man(x).replace(" 원", "")}</button>)}
        <button type="button" className="opt" style={{ minHeight: 48 }} aria-pressed={!!v.balance && won === v.balance} onClick={() => setAmount((v.balance ?? 0).toLocaleString("ko-KR"))}>남은 전부</button></div>
      <div className="field mt-12"><label htmlFor="rcvon">받은 날</label><input id="rcvon" type="date" className="inp" value={on} onChange={(e) => setOn(e.target.value)} disabled={busy} /></div>
      <div className="field mt-12"><label htmlFor="ev">증빙 위치</label><input id="ev" className="inp" value={evidence} placeholder="예: 은행 앱 이체 내역 1/10" maxLength={200} onChange={(e) => setEvidence(e.target.value)} disabled={busy} />
        <p className="help">증빙이 있어야 잔액에서 빼요. 증빙 없는 “갚았어”는 확인 요청으로 남아요.</p></div>
      <button type="button" className="btn pri mt-16" disabled={busy || !won || !evidence.trim() || !on}
        onClick={() => run(() => v15.repay(L.loan_id, { amount: won, on, evidence_ref: evidence.trim() }), "받은 돈을 기록했어요.")}>{busy ? "기록하고 있어요…" : "기록하기"}</button>
    </>}
    <SecT title="판단 기록" />
    {v.cases?.length ? <ul className="tl">{v.cases.map((c) => <li key={c.case.case_id}><span className={`dot ${c.case.decision === "HOLD" ? "hold" : "done"}`} /><div>
      <b>{c.case.summary}</b><span>{new Date(c.case.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })} · <Dec d={c.case.decision} />{c.meta.invalidated ? " · 이후 무효" : ""}</span></div></li>)}</ul>
      : <p className="td-empty">아직 판단 기록이 없어요.</p>}
    <LoanGoal loanId={L.loan_id} onChange={() => setReload((n) => n + 1)} />
    <LoanRelation loanId={L.loan_id} />
    {!done && <LoanTalk v={v} onChange={() => setReload((n) => n + 1)} />}
  </>);
}
