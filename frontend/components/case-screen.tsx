"use client";
import { changeConditions } from "@/lib/decision-change";
import { CorrectionImpact } from "@/components/correction-impact";
import { RecoveryCompare } from "@/components/recovery-compare";
import { DisputeRoutes } from "@/components/dispute-routes";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Banner, Button, TextArea, Callout, Checklist, Chip, ConsultTable, DecisionChip, ProgressSteps, SectionHeader, Sheet, Stat, Stats, Tabs, TabPanel } from "@/components/ui";
import { ProductShell } from "./product-shell";
import { NoticeForm } from "./notice-form";
import { GoalEntry } from "./goal-entry";
import { api, API_BASE, ApiError, errorMessage, getCase, v15 } from "@/lib/api";
import { monitorCase, STEPS } from "@/lib/case-monitor";
import { canApprove, invalidatePending, DRAFT_LABEL, holdTitle, isPending, missingLabel, moneyLabel, ROUTE_LABEL } from "@/lib/presentation";
import { MOCK_SEND_NOTICE, formatDate } from "@/lib/copy";
import type { Case, Draft, Pass, ProgressEvent } from "@/lib/types";

const STEP_LABELS = ["공지를 받았어요", "이전 기록과 관련성을 확인했어요", "계약·결제 기록을 확인했어요", "근거 자료 연결 상태를 확인했어요", "금액과 요건을 확인했어요", "요청서를 준비했어요"];
export function CaseScreen({ id }: { id: string }) {
  const [editing, setEditing] = useState<string | null>(null);
  const [body, setBody] = useState("");
  const router = useRouter();
  const [data, setData] = useState<Case | null>(null);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [passes, setPasses] = useState<Pass[]>([]);
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [missing, setMissing] = useState<string[]>([]);
  const [fallback, setFallback] = useState(false);
  const [tab, setTab] = useState("analysis");
  const [selected, setSelected] = useState<Draft | null>(null);
  const [pending, setPending] = useState(false);
  const [reload, setReload] = useState(0);
  const [latestCase, setLatestCase] = useState<string | null>(null);
  const lock = useRef(false);
  useEffect(() => {
    const abort = new AbortController();
    api.passes(abort.signal).then(setPasses).catch(() => {});
    const stop = monitorCase({ caseId: id, streamUrl: `${API_BASE}/api/cases/${encodeURIComponent(id)}/stream`,
      read: (signal) => getCase(id, signal), createStream: (url) => new EventSource(url, { withCredentials: true }),
      onStep: (event) => setEvents((old) => [...old.filter((e) => e.step !== event.step), event]),
      onReady: (value) => {
        setData(value);
        api.drafts(id, abort.signal).then(setDrafts).catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
        // 정정 공지로 새 사건이 생겼다면 옛 사건에서 먼저 알려요 (승인은 서버가 409 stale로도 막아요).
        v15.cases(abort.signal).then((all) => { const next = all.find((c) => c.supersedes_case_id === id); if (next) setLatestCase(next.case_id); }).catch(() => {});
      },
      onError: setError, onFallback: () => setFallback(true),
    });
    return () => { abort.abort(); stop(); };
  }, [id, reload]);
  const pass = passes.find((p) => p.pass_id === data?.pass_id);
  function retry() { setError(""); setFallback(false); setReload((n) => n + 1); }
  async function act(draft: Draft, action: "approve" | "reject" | "edit") {
    if (lock.current || latestCase || (action === "approve" && !canApprove(draft)) || !isPending(draft) || data?.decision !== "ACTION") return;
    lock.current = true; setPending(true); setError(""); setNotice(""); setMissing([]); setLatestCase(null);
    try {
      const result = action === "edit" ? await api.edit(draft.draft_id, body.trim()) : await api.act(draft.draft_id, action);
      setDrafts((old) => old.map((d) => d.draft_id === draft.draft_id ? result : d));
      setSelected(null);
      setEditing(null);
      setNotice(action === "edit" ? "새 버전으로 저장했어요. 내용을 다시 확인해 주세요." : action === "approve" ? "모의 발송함에 저장했어요. 실제 제출은 직접 해 주세요." : "요청서를 거절했어요. 모의 발송함에는 저장하지 않았어요.");
    } catch (e) {
      setSelected(null); setError(errorMessage(e));
      if (e instanceof ApiError) {
        const fail = e.data;
        if (fail.error === "banned_words" && fail.words?.length) {
          setError("다음 표현을 바꿔 주세요. " + fail.words.join(", "));
        }
        if (fail.draft) setDrafts((old) => old.map((d) => d.draft_id === fail.draft!.draft_id ? fail.draft! : d));
        setMissing(fail.missing_info || fail.draft?.missing_info || []);
        if (fail.error === "incomplete" && !fail.draft?.citations?.length) setMissing((old) => [...old, "검증된 근거 인용"]);
        // 고친 본문이 확인된 금액을 빠뜨리거나 확인되지 않은 금액을 넣으면 서버가 이유를 돌려줘요 (UI-08)
        if (fail.error === "incomplete" && fail.info_issues?.length) setMissing((old) => [...old, ...fail.info_issues!]);
        if (fail.error === "stale") {
          setEditing(null);
          setLatestCase(fail.new_case_id || null);
          if (fail.new_case_id) setDrafts(invalidatePending);
          if (!fail.new_case_id && !fail.new_draft_id) {
            setDrafts([]);
            setReload(n => n + 1);
          }
          if (!fail.new_case_id && fail.new_draft_id) {
            try {
              const updated = await api.draft(fail.new_draft_id);
              setDrafts((old) => old.map((d) => d.draft_id === draft.draft_id ? updated : d));
            } catch { setError("새 요청서를 불러오지 못했어요. 사건을 다시 불러와 주세요."); }
          }
        }
      }
    } finally { lock.current = false; setPending(false); }
  }
  const clauses = pass?.contract.clauses?.filter(c => !c.text.includes("데이터·도메인이 채움"));
  const cites = drafts.flatMap((d) => d.citations || []).filter((c, i, all) => all.findIndex((other) => other.citation_id === c.citation_id) === i);
  return <ProductShell current="/" back="/" title="내 이용권 확인"><div className="sj td-sj">
    <SectionHeader level="display" eyebrow="내 이용권 확인" title={data?.summary || "내 이용권과 대조하고 있어요"} />
    {error && <div className="product-section" ref={el => { el?.scrollIntoView({ block: "nearest" }); }}><Banner title={error}>
      {missing.length > 0 && <Checklist items={missing.map((label) => ({ label: missingLabel(label), checked: false }))} />}
      {latestCase ? <Button onClick={() => router.push(`/cases/${encodeURIComponent(latestCase)}`)}>최신 사건 확인하기</Button> : <Button onClick={retry}>사건 다시 불러오기</Button>}
    </Banner></div>}
    {notice && <div className="product-section" ref={el => { el?.scrollIntoView({ block: "nearest" }); }}><Banner tone="done" title={notice}><Link className="sj-btn sj-btn--text" href="/records">처리 기록 보기</Link></Banner></div>}
    {!data ? !error && <section className="product-section" aria-label="확인 진행 상황">
      <p role="status">{fallback ? "연결 상태를 확인하며 2초마다 사건을 다시 불러오고 있어요." : "서버에서 전한 확인 단계를 보여 드려요."}</p>
      <ProgressSteps steps={events.filter((e) => STEPS.includes(e.step as typeof STEPS[number])).map((e) => ({ event: e.step, label: STEP_LABELS[STEPS.indexOf(e.step as typeof STEPS[number])], state: "done" }))} />
    </section> : <>
      <div className="product-section"><DecisionChip decision={data.decision} /> {pass?.member.display_name} · {pass?.contract.product_name}</div>
      {(data.decision === "ACTION" || data.decision === "HOLD") && !latestCase && <GoalEntry caseId={id} />}
      {data.decision === "ACTION" && !latestCase && data.reasons.includes("expiry_shortened") && <div className="product-section"><Callout lead="기한 확인">가게가 기한을 되돌리거나 남은 횟수를 환급하겠다고 답하면 그 답을 새 공지로 넣어 주세요. 다시 판단할게요.</Callout></div>}
      {data.decision === "ACTION" && !latestCase && !data.reasons.includes("expiry_shortened") && <div className="product-section"><Callout lead="환불 확인">가게가 환불 날짜를 약속했다면 적어 두세요. 그날이 지나면 받았는지 여쭤볼게요.
        {" "}<Link className="sj-btn sj-btn--text" href={`/cases/${encodeURIComponent(id)}/refund`}>환불 예정일·받았는지 기록하기</Link></Callout></div>}
      {data.classification?.evidence_quote && <blockquote className="notice-quote"><strong>받은 소식 발췌</strong><p>{data.classification.evidence_quote}</p></blockquote>}
      {data.supersedes_case_id && <div className="product-section"><Banner title="정정 공지를 기준으로 다시 확인했어요.">이전 요청서는 사용할 수 없어요.</Banner></div>}
      {data.supersedes_case_id && <CorrectionImpact caseId={id} />}
      {latestCase && <div className="product-section"><Banner tone="warn" title="정정 공지로 다시 판단했어요.">이 사건의 요청서는 더 이상 승인할 수 없어요.
        {" "}<Button variant="text" onClick={() => router.push(`/cases/${encodeURIComponent(latestCase)}`)}>최신 사건 확인하기</Button></Banner></div>}
      {data.decision !== "ACTION" ? <div className="product-section"><Banner tone={data.decision === "SILENT" ? "quiet" : "warn"} title={data.decision === "SILENT" ? "새 할 일을 만들지 않았어요." : holdTitle(data.reasons)}>{data.summary}</Banner>
        <Checklist items={(data.checklist || []).map((label) => ({ label: missingLabel(label), checked: false }))} />
        {changeConditions(data.reasons).length > 0 && <div className="product-section"><Callout lead="판단이 바뀌려면">{changeConditions(data.reasons).join(" ")}</Callout></div>}
        <Link href="/records" className="sj-btn sj-btn--text">이유와 처리 기록 보기</Link></div> : <>
        <Tabs id="case" label="사건 상세" value={tab} onChange={setTab} items={[{ value: "analysis", label: "확인 결과" }, { value: "consult", label: "근거 보기" }, { value: "drafts", label: "요청서", count: drafts.length }]} />
        <TabPanel id="case" value={tab}><div className="product-section">
          {tab === "consult" ? pass && clauses?.length ? <ConsultTable
            papers={[{ meta: `${pass.business.name} · 계약서`, metaRight: `계약 버전 ${pass.contract.version ?? 1}`, blocks: clauses.map((clause, index) => ({ heading: clause.title, text: clause.text, mark: index + 1, highlight: false })) }]}
            notes={clauses.map((clause) => ({ title: clause.title, body: clause.text }))} onDone={() => setTab("analysis")} /> : <Callout>계약서 원문을 아직 불러오지 못했어요. 확인 결과의 자료 목록을 먼저 봐 주세요.</Callout> : null}
          {tab === "analysis" && <>
            <Stats><Stat value={moneyLabel(data.money?.unused_value)} label="아직 받지 못한 수업 · 단순 환산" /><Stat value={moneyLabel(data.money?.remaining_installment_principal)} label="앞으로 낼 할부 원금" tone="due" /><Stat value={data.money?.remaining_sessions ?? "확인 필요"} label="남은 수업 횟수" /><Stat value={data.money?.next_billing_on ? formatDate(data.money.next_billing_on) : "해당 없음·미확인"} label="다음 할부 청구일" /></Stats>
            <div className="product-section"><Callout>{data.money?.basis || "계산 근거를 추가로 확인해야 해요."} 두 금액은 서로 달라 더하지 않아요. 실제 환급액은 아직 정해지지 않았어요.</Callout></div>
            <SectionHeader title="준비한 경로와 제외한 이유" />
            <Checklist items={(data.routes || []).map((route) => ({ label: `${ROUTE_LABEL[route]} 요청서`, checked: true }))} />
            {(data.excluded_routes || []).map((r) => <p key={r.route}>{ROUTE_LABEL[r.route]} · {r.reason}</p>)}
            <RecoveryCompare caseId={id} />
            <DisputeRoutes caseId={id} />
            <div className="product-actions"><Button onClick={() => setTab("drafts")}>요청서 검토하기</Button><Button variant="outline" onClick={() => setTab("consult")}>계약서 확인하기</Button></div><SectionHeader title="확인할 자료" /><Checklist items={(data.checklist || []).map((label) => ({ label: missingLabel(label), checked: false }))} />
            <SectionHeader title="요청서에 연결된 근거" />{cites.length ? cites.map((c) => <article key={c.citation_id} className="product-document"><h3 className="sj-subtitle">{c.article}</h3><p>{c.quote}</p><p className="sj-caption">출처 {c.source_id} {c.source_version || ""}</p></article>) : <Callout>검증된 근거 인용이 아직 연결되지 않았어요.</Callout>}
          </>}
          {tab === "drafts" && <><Callout>{MOCK_SEND_NOTICE}</Callout>{drafts.length === 0 && <p>아직 준비된 요청서가 없어요.</p>}
            {drafts.map((draft) => <article className="product-document" key={draft.draft_id}>
              <SectionHeader title={draft.title} eyebrow={`${ROUTE_LABEL[draft.route]} 요청서`} action={<Chip tone={draft.status === "mock_sent" ? "action" : isPending(draft) ? "hold" : "silent"}>{DRAFT_LABEL[draft.status ?? "pending_approval"]}</Chip>} />
              {editing === draft.draft_id ? <>
                <TextArea maxLength={5000} label="요청서 본문 수정" value={body} disabled={pending} onChange={(e) => setBody(e.target.value)} />
                <div className="product-actions">
                  <Button disabled={pending || !body.trim() || body.trim() === draft.body} onClick={() => act(draft, "edit")}>새 버전 저장</Button>
                  <Button variant="outline" disabled={pending} onClick={() => setEditing(null)}>수정 취소</Button>
                </div>
              </> : <div className="product-draft-body">{draft.body}</div>}
              {isPending(draft) && !draft.citations?.length && <Callout>근거를 확인할 때까지 승인할 수 없어요.</Callout>}
              {!!draft.missing_info?.length && <h3 className="sj-subtitle">채워야 할 것</h3>}
              <Checklist items={(draft.missing_info || []).map((label) => ({ label: missingLabel(label), checked: false }))} />
              {(draft.evidence || []).length > 0 && <Checklist items={draft.evidence!.map((e) => ({ label: e.label, checked: true }))} />}
              <div className="product-actions"><Button disabled={pending || !!editing || !canApprove(draft)} onClick={() => setSelected(draft)}>내용 확인 후 모의 발송하기</Button><Button variant="outline" disabled={pending || !!editing || !isPending(draft)} onClick={() => act(draft, "reject")}>이 요청서 거절하기</Button>
                <Button variant="text" disabled={pending || !!editing || !isPending(draft)} onClick={() => { setBody(draft.body); setEditing(draft.draft_id); }}>본문 수정</Button></div>
            </article>)}
          </>}
        </div></TabPanel>
      </>}
      {!latestCase && <details className="product-section"><summary>정정 공지가 왔나요?</summary><NoticeForm correctsNoticeId={data.notice_id} passId={data.pass_id} /></details>}
    </>}
    <Sheet open={!!selected} onClose={() => { if (!pending) setSelected(null); }} title="모의 발송함에 저장할까요?" footer={<><Button variant="outline" disabled={pending} onClick={() => setSelected(null)}>돌아가기</Button><Button disabled={pending || !selected || !canApprove(selected)} onClick={() => selected && act(selected, "approve")}>{pending ? "저장 중…" : "승인하고 모의 발송함에 저장"}</Button></>}>
      <p>{selected?.title}</p>
      {!!selected?.missing_info?.length && <Callout lead="채워야 할 것">{selected.missing_info.map(missingLabel).join(" · ")}</Callout>}<div className="product-draft-body">{selected?.body}</div><Callout>{MOCK_SEND_NOTICE}</Callout>
    </Sheet>
  </div></ProductShell>;
}
