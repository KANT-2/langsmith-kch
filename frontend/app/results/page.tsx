"use client";
// 결과물 보관함. 새로 저장하는 곳이 아니라, 이미 저장된 요청서·보낼 말·계약서를 종류별로 모아 보여요.
// 요청서 GET /api/cases/{id}/drafts · 보낼 말 GET /api/loan-artifacts/{id} · 계약 자료 GET /api/passes.
import Link from "next/link";
import { useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { Failed, Loading, useServer } from "@/components/td/state";
import { RowLink, State } from "@/components/td/flow";
import { ResultReportCard } from "@/components/result-report-card";
import { SCENE } from "@/components/td/ui";
import { api, v15, type LoanArtifact } from "@/lib/api";
import { formatDate, MOCK_SEND_NOTICE } from "@/lib/copy";
import { DRAFT_LABEL, ROUTE_LABEL } from "@/lib/presentation";
import { passTag, placeOf } from "@/lib/today";
import type { Draft, Pass } from "@/lib/types";

type Item = { key: string; kind: "draft" | "talk" | "paper"; href: string; title: string; sub: string; end: string };
type F = "all" | Item["kind"];
const LABEL: Record<F, string> = { all: "전체", draft: "요청서", talk: "보낼 말", paper: "계약서" };
const TALK: Record<string, string> = { pending_approval: "검토 대기", mock_sent: "저장함", declined: "보내지 않음" };

async function load(signal: AbortSignal): Promise<Item[]> {
  const [cases, passes, loans] = await Promise.all([v15.cases(signal), api.passes(signal), v15.loans(signal)]);
  const act = cases.filter((c) => c.decision === "ACTION");
  const drafts = (await Promise.all(act.map((c) => api.drafts(c.case_id, signal).then((l) => l.map((d) => ({ c, d }))).catch(() => [] as { c: typeof c; d: Draft }[])))).flat();
  const views = await Promise.all(loans.map((l) => v15.loan(l.loan.loan_id, signal).catch(() => l)));
  const talks = (await Promise.all(views.flatMap((v) => (v.cases ?? []).flatMap((c) => c.case.artifact_ids ?? []).map((id) => v15.loanArtifact(id, signal).then((a) => ({ v, a })).catch(() => null)))))
    .filter((x): x is { v: typeof views[number]; a: LoanArtifact } => !!x);
  const name = (id: string) => { const p = passes.find((x) => x.pass_id === id); return p ? [placeOf(p), passTag(p, passes)].filter(Boolean).join(" · ") : "이용권"; };
  return [
    ...drafts.map(({ c, d }): Item => ({ key: d.draft_id, kind: "draft", href: `/cases/${encodeURIComponent(c.case_id)}?view=drafts`, title: d.title, sub: `${d.route ? ROUTE_LABEL[d.route] : "받는 곳"}에 낼 글 · ${name(c.pass_id)}`, end: d.status === "mock_sent" ? "저장함" : DRAFT_LABEL[d.status ?? "pending_approval"] ?? "" })),
    ...talks.map(({ v, a }): Item => ({ key: a.artifact_id, kind: "talk", href: `/loans/${encodeURIComponent(v.loan.loan_id)}`, title: `${v.loan.counterparty_ref}에게 보낼 말`, sub: a.body.slice(0, 40), end: TALK[a.status] ?? "" })),
    ...passes.filter((p) => (p.contract.clauses?.length ?? 0) > 0).map((p: Pass): Item => ({ key: p.pass_id, kind: "paper", href: `/passes/${encodeURIComponent(p.pass_id)}`, title: `${placeOf(p)} 계약서`, sub: [passTag(p, passes), `조항 ${p.contract.clauses!.length}개`].filter(Boolean).join(" · "), end: formatDate(p.contract.signed_on) })),
  ];
}

export default function Results() {
  const { data, error, reload } = useServer<Item[]>(load);
  const [f, setF] = useState<F>("all");
  const shell = (b: React.ReactNode) => <ProductShell current="/results" back="/me" title="결과물 보관함">{b}</ProductShell>;
  if (error) return shell(<Failed message={error} onRetry={reload} />);
  if (!data) return shell(<Loading>모아 둔 결과물을 찾고 있어요.</Loading>);
  if (!data.length) return shell(<State face={SCENE.empty} title="아직 모아 둔 게 없어요" action={<Link className="btn pri" href="/register">약속 등록하기</Link>}>떼돈이 요청서나 보낼 말을 만들면 여기에 모여요.</State>);
  const show = (["draft", "talk", "paper"] as const).filter((k) => f === "all" || f === k);
  return shell(<>
    <div className="filters wrap" role="group" aria-label="결과물 종류">{(Object.keys(LABEL) as F[]).map((k) => <button key={k} type="button" aria-pressed={f === k} onClick={() => setF(k)}>{LABEL[k]} {k === "all" ? data.length : data.filter((x) => x.kind === k).length}</button>)}</div>
    {show.map((k) => { const list = data.filter((x) => x.kind === k);
      return list.length ? <section key={k}><h2 className="lbl-s">{LABEL[k]}</h2>{k === "draft" && <p className="help">{MOCK_SEND_NOTICE}</p>}
        {list.map((x) => <RowLink key={x.key} href={x.href} title={x.title} sub={x.sub} end={x.end} />)}</section>
        : f === k ? <p className="p dim mt-24" key={k}>아직 {LABEL[k]}가 없어요.</p> : null; })}
    {f === "all" && <div className="folds"><ResultReportCard /></div>}
  </>);
}
