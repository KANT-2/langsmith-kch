"use client";
// 양도·양수 진행 기록: 조건 합의 → 입금 → 명의 변경 → 이용 확인 → 마무리.
// 떼돈은 돈을 보내거나 명의를 바꾸지 않아요. 상대방 동의도 내가 적은 내용이라고 화면에서 밝혀요.
import { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ProductShell } from "@/components/product-shell";
import { Fold, Lead, RowLink, State, TaskTimeline } from "@/components/td/flow";
import { Failed, Loading, useAction, useServer } from "@/components/td/state";
import { Guard, Kv, man, type ChipTone } from "@/components/td/ui";
import { AmountField, DateField, amountOf, todayKst, withCommas } from "@/components/ui/fields";
import { formatDate } from "@/lib/copy";
import { CANCEL_LABEL, dealError, dealSteps, deals, totalLine, type CancelReason, type Deal, type DealRole, type DealStatus } from "@/lib/transfer-deal";

const TONE: Record<DealStatus, ChipTone> = { NEGOTIATING: "amber", AGREED: "forest", IN_PROGRESS: "forest", HANDOVER_PENDING: "forest", COMPLETED: "forest", CANCELLED: "line" };
const roleLabel = (r: DealRole) => r === "buyer" ? "넘겨받는 쪽" : "넘기는 쪽";
type Act = (key: string, job: () => Promise<Deal>) => void;

export default function Page() {
  return <Suspense><Route /></Suspense>;
}

function Route() {
  const id = useSearchParams().get("id");
  return id ? <Detail key={id} id={id} /> : <List />;
}

function List() {
  const { data, error, reload } = useServer((signal) => deals.list(signal));
  return <ProductShell title="내 양도 진행 기록" current="/passes" back="/transfers">
    {error ? <Failed message={error} onRetry={reload} /> : !data ? <Loading>진행 기록을 불러오고 있어요.</Loading>
      : data.items.length ? data.items.map((d) => <RowLink key={d.deal_id} href={`/transfers/deal?id=${encodeURIComponent(d.deal_id)}`}
        chip={d.status_label} tone={TONE[d.status]} title={d.title} sub={roleLabel(d.role)} />)
      : <State face="E10" title="아직 진행 기록이 없어요" action={<Link className="btn pri" href="/transfers">양도 조건 확인하기</Link>}>조건을 확인한 뒤 진행 기록을 시작할 수 있어요.</State>}
  </ProductShell>;
}

function Detail({ id }: { id: string }) {
  const { data: d, setData, error, reload } = useServer((signal) => deals.get(id, signal));
  const { busy, run } = useAction();
  const [failed, setFailed] = useState("");
  const shell = (body: React.ReactNode) => <ProductShell title="양도 진행 기록" current="/passes" back="/transfers/deal">{body}</ProductShell>;
  if (error) return shell(<Failed message={error} onRetry={reload} />);
  if (!d) return shell(<Loading>진행 기록을 불러오고 있어요.</Loading>);
  const act: Act = (key, job) => run(key, async () => {
    setFailed("");
    try { setData(await job()); } catch (e) { setFailed(dealError(e)); }
  });
  const buyer = d.role === "buyer", t = d.terms, off = !!busy;
  const agreed = d.status !== "NEGOTIATING" && !d.closed;
  return shell(<>
    <Lead chip={d.status_label} tone={TONE[d.status]} title={d.title}>{roleLabel(d.role)}{d.demo_listing ? " · 가상 양도글" : ""}</Lead>
    {d.warnings.map((w) => <div className="mt-12" key={w}><Guard icon="alert" tone="amber">{w}</Guard></div>)}
    <div className="mt-20"><TaskTimeline groups={[{ title: "진행 순서", steps: dealSteps(d).map((s) => ({ ...s, detail: s.detail?.match(/^\d{4}-/) ? formatDate(s.detail) : s.detail })) }]} /></div>
    {failed && <div className="td-err mt-12" role="alert">{failed} <button type="button" className="btn text" onClick={() => { setFailed(""); reload(); }}>새로 불러오기</button></div>}

    <div className="mt-20">
      <Kv k="거래 금액" v={t.price == null ? "아직 몰라요" : man(t.price)} small={d.money.price_per_session != null ? `1회 ${d.money.price_per_session.toLocaleString("ko-KR")}원` : undefined} />
      <Kv k="양도 수수료" v={t.fee == null ? "아직 몰라요" : t.fee ? man(t.fee) : "없음"} small={t.fee && t.fee_payer ? `${roleLabel(t.fee_payer)}에서 내요` : undefined} />
      <Kv k={buyer ? "내가 쓰는 돈" : "내가 받는 돈"} v={totalLine(d)} />
      <Kv k="넘기는 이용권" v={t.remaining_sessions == null ? "횟수 미확인" : `${t.remaining_sessions}회`} small={t.expires_on ? `${formatDate(t.expires_on)}까지` : "만료일 미확인"} />
      <Kv k="명의 바꿀 날" v={t.handover_on ? formatDate(t.handover_on) : "아직 안 정했어요"} />
    </div>

    {/* 폼은 저장할 때마다 서버 값으로 다시 시작해요 */}
    {agreed && <Checks key={`c${d.version}`} d={d} off={off} act={act} />}
    {d.status === "HANDOVER_PENDING" && <button type="button" className="btn pri mt-16" disabled={off} onClick={() => act("done", () => deals.complete(d))}>모두 확인했어요. 기록 마치기</button>}
    {!d.closed && <div className="folds">
      <Fold title={agreed ? "조건 고치기" : "조건 적기"} sub={agreed ? "고치면 서로 다시 동의해야 해요" : undefined} open={!agreed && d.missing_terms.length > 0}><Terms key={`t${d.version}`} d={d} off={off} act={act} /></Fold>
    </div>}
    {d.status === "NEGOTIATING" && <Agree d={d} off={off} act={act} />}
    {!d.closed && <div className="folds"><Fold title="거래 그만두기" sub="지금까지 적은 내용은 남아요">
      {(Object.keys(CANCEL_LABEL) as CancelReason[]).map((r) => <button key={r} type="button" className="btn sec mt-8" disabled={off} onClick={() => act("cancel", () => deals.cancel(d, r))}>{CANCEL_LABEL[r]}</button>)}
    </Fold></div>}

    {d.status === "COMPLETED" && <div className="mt-16">{buyer
      ? <RowLink href="/register" title="넘겨받은 이용권 등록하기" sub="내 약속에 넣으면 만료일을 챙겨 드려요" />
      : d.pass_id && <RowLink href={`/passes/${encodeURIComponent(d.pass_id)}`} title="넘긴 이용권 보기" sub="이용권 기록은 바꾸지 않고 그대로 뒀어요" />}</div>}
    {d.closed?.reason && <p className="sub mt-16">그만둔 이유 · {CANCEL_LABEL[d.closed.reason]}</p>}
    <div className="mt-20"><Guard>{d.note}</Guard></div>
  </>);
}

function Agree({ d, off, act }: { d: Deal; off: boolean; act: Act }) {
  const mine = d.agreed.me === d.terms_version, other = d.agreed.other === d.terms_version;
  if (d.missing_terms.length) return <section className="mt-16" aria-label="더 정할 것"><b>동의하기 전에 정할 것</b>
    <ul className="needs">{d.missing_terms.map((m) => <li key={m.code}>{m.label}</li>)}</ul></section>;
  return <div className="mt-16">
    <button type="button" className={`btn ${mine ? "sec" : "pri"}`} disabled={off || mine} onClick={() => act("me", () => deals.agree(d, "me"))}>{mine ? "나는 동의했어요" : "이 조건에 동의해요"}</button>
    <button type="button" className={`btn ${mine && !other ? "pri" : "sec"} mt-8`} disabled={off || other} onClick={() => act("other", () => deals.agree(d, "other"))}>{other ? "상대방도 동의했다고 적었어요" : "상대방에게 동의 답변을 받았어요"}</button>
  </div>;
}

function Seg<T extends string>({ id, label, value, options, disabled, onChange }: { id: string; label: string; value: T | null; options: [T, string][]; disabled: boolean; onChange: (v: T) => void }) {
  return <div className="field mt-16"><label id={id}>{label}</label><div className="seg" role="group" aria-labelledby={id}>
    {options.map(([k, l]) => <button key={k} type="button" disabled={disabled} aria-pressed={value === k} onClick={() => onChange(k)}>{l}</button>)}</div></div>;
}

function Terms({ d, off, act }: { d: Deal; off: boolean; act: Act }) {
  const t = d.terms, text = (n: number | null) => n == null ? "" : withCommas(String(n)) || "0";
  const [price, setPrice] = useState(text(t.price));
  const [fee, setFee] = useState(text(t.fee));
  const [payer, setPayer] = useState<DealRole | null>(t.fee_payer);
  const [left, setLeft] = useState(t.remaining_sessions == null ? "" : String(t.remaining_sessions));
  const [expires, setExpires] = useState(t.expires_on ?? "");
  const [handover, setHandover] = useState(t.handover_on ?? "");
  const [consent, setConsent] = useState<"yes" | "no" | "unknown">(t.center_consent == null ? "unknown" : t.center_consent ? "yes" : "no");
  const feeWon = amountOf(fee);
  const save = () => act("terms", () => deals.terms(d, { price: amountOf(price), fee: feeWon, fee_payer: feeWon ? payer : null,
    remaining_sessions: left === "" ? null : Number(left), expires_on: expires || null, handover_on: handover || null, center_consent: consent === "unknown" ? null : consent === "yes" }));
  return <>
    <AmountField id="deal-price" label="거래 금액" value={price} max={1_000_000_000} disabled={off} onChange={setPrice} />
    <AmountField id="deal-fee" className="mt-16" label="양도 수수료" value={fee} max={1_000_000_000} disabled={off} onChange={setFee} help="센터가 없다고 하면 0을 적어 주세요." />
    {!!feeWon && <Seg id="deal-payer" label="수수료는 누가 내나요?" value={payer} disabled={off} onChange={setPayer} options={[["seller", "넘기는 쪽"], ["buyer", "넘겨받는 쪽"]]} />}
    <div className="field mt-16"><label htmlFor="deal-left">남은 횟수</label><input id="deal-left" className="inp" inputMode="numeric" value={left} disabled={off} maxLength={5} onChange={(e) => setLeft(e.target.value.replace(/\D/g, ""))} /></div>
    <DateField id="deal-expires" className="mt-16" label="만료일" value={expires} disabled={off} onChange={setExpires} />
    <DateField id="deal-handover" className="mt-16" label="명의 바꿀 날" value={handover} max={expires || undefined} disabled={off} onChange={setHandover} />
    <Seg id="deal-consent" label="센터가 명의 변경에 동의했나요?" value={consent} disabled={off} onChange={setConsent} options={[["yes", "네"], ["no", "아니요"], ["unknown", "아직 몰라요"]]} />
    <button type="button" className="btn pri mt-16" disabled={off} onClick={save}>조건 저장하기</button>
  </>;
}

function Checks({ d, off, act }: { d: Deal; off: boolean; act: Act }) {
  const buyer = d.role === "buyer", c = d.checks, today = todayKst();
  const [paid, setPaid] = useState(c.paid_amount ? withCommas(String(c.paid_amount)) : "");
  const [registered, setRegistered] = useState(c.registered_on ?? "");
  const [usable, setUsable] = useState(c.usable_on ?? "");
  const save = () => act("checks", () => deals.checks(d, { paid_amount: amountOf(paid) ?? 0, registered_on: registered || null, usable_on: usable || null }));
  return <section className="mt-20" aria-label="확인한 내용 적기">
    <h2 className="h-md">직접 확인한 것만 적어 주세요</h2>
    <AmountField id="deal-paid" className="mt-12" label={buyer ? "지금까지 보낸 돈" : "지금까지 받은 돈"} value={paid} max={d.terms.price ?? undefined} disabled={off} onChange={setPaid}
      help={buyer ? "수수료를 뺀 거래 대금만 적어요." : "내 계좌에 들어온 금액을 적어요."} />
    <DateField id="deal-registered" className="mt-16" label="센터에서 명의를 바꾼 날" optional value={registered} max={today} disabled={off} onChange={setRegistered} />
    <DateField id="deal-usable" className="mt-16" label={buyer ? "내 이름으로 이용되는지 확인한 날" : "구매자가 이용할 수 있다고 확인한 날"} optional value={usable} max={today} disabled={off} onChange={setUsable} />
    <button type="button" className={`btn ${d.status === "HANDOVER_PENDING" ? "sec" : "pri"} mt-16`} disabled={off} onClick={save}>확인한 내용 저장하기</button>
  </section>;
}
