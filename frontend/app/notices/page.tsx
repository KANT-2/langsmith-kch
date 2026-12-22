"use client";
// N1 받은 소식 (v1.5). 전달한 공지와 판단 결과는 /api/cases. 정정·재전달도 같은 목록에서 구분해요.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Chip, Dec, Face } from "@/components/td/ui";
import { NoticeForm } from "@/components/notice-form";
import { api, errorMessage, v15 } from "@/lib/api";
import type { Case, Pass } from "@/lib/types";

type F = "all" | "need" | "fix" | "quiet";
const TYPE: Record<string, string> = { closure: "운영 종료", transfer: "양도", suspension: "휴업", rumor: "소문", other: "기타 소식" };

export default function Notices() {
  const [data, setData] = useState<{ cases: Case[]; passes: Pass[] } | null>(null);
  const [error, setError] = useState("");
  const [f, setF] = useState<F>("all");
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([v15.cases(abort.signal), api.passes(abort.signal)])
      .then(([cases, passes]) => { if (!abort.signal.aborted) setData({ cases: cases.slice().reverse(), passes }); })
      .catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, []);
  const write = <Link className="ib" href="/notices/new" aria-label="받은 소식 전달하기"><TdIcon name="plus" /></Link>;
  const shell = (b: React.ReactNode) => <ProductShell current="/notices" title="받은 소식" action={write}>{b}</ProductShell>;
  if (error) return shell(<div className="td-err" role="alert">{error}</div>);
  if (!data) return shell(<p className="sub" role="status">소식을 불러오고 있어요.</p>);
  const kind = (c: Case): F => c.supersedes_case_id ? "fix" : c.decision === "SILENT" ? "quiet" : "need";
  const rows = data.cases.filter(c => f === "all" || kind(c) === f);
  const count = (k: F) => data.cases.filter(c => kind(c) === k).length;
  const pass = (id: string) => data.passes.find(p => p.pass_id === id);
  return shell(<>
    <div className="card mint-soft with-peek" style={{ marginTop: 56, marginBottom: 20 }}>
      <span className="peek tr" aria-hidden="true" style={{ width: 72, top: -50 }}><Face k="E12" /></span>
      <h2 className="h-md">새 공지를 전달해 주세요</h2><p className="sub">공지 원문은 판단을 위한 자료로만 확인해요.</p>
      <div className="sj"><NoticeForm /></div>
    </div>
    <div className="filters" role="group" aria-label="소식 거르기">
      {([["all", `전체 ${data.cases.length}`], ["need", `확인 필요 ${count("need")}`], ["fix", `정정됨 ${count("fix")}`], ["quiet", `새 내용 없음 ${count("quiet")}`]] as [F, string][])
        .map(([v, l]) => <button key={v} type="button" aria-pressed={f === v} onClick={() => setF(v)}>{l}</button>)}
    </div>
    <div className="stack mt-16">
      {rows.map(c => { const p = pass(c.pass_id); const t = c.classification?.notice_type;
        return <Link key={c.case_id} className={`card press ${c.decision === "SILENT" ? "flat" : ""}`} style={c.decision === "SILENT" ? { background: "transparent" } : undefined} href={`/cases/${encodeURIComponent(c.case_id)}`}>
          <div className="row between"><span className="srow">{c.supersedes_case_id ? <Chip tone="amber">정정 공지</Chip> : t ? <Chip tone={t === "closure" ? "coral" : "line"}>{TYPE[t] ?? t}</Chip> : null}<Dec d={c.decision} /></span>
            <span className="cap">{new Date(c.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })}</span></div>
          <h3 className="h-md mt-12">{p ? `${p.business.name} ${p.business.branch ?? ""}` : "이용권"}</h3>
          <p className="sub">{c.classification?.evidence_quote ? `“${c.classification.evidence_quote}”` : c.summary}</p>
          {c.decision !== "SILENT" && <div className="srow mt-12"><Chip tone="line">직접 전달</Chip>{c.decision === "ACTION" ? <Chip tone="forest">사실 확인됨</Chip> : <Chip tone="amber">근거 부족</Chip>}</div>}
        </Link>; })}
      {!rows.length && <p className="td-empty">{data.cases.length ? "이 조건에 맞는 소식이 없어요." : "아직 전달한 소식이 없어요. 센터에서 받은 공지를 전달해 주세요."}</p>}
    </div>
  </>);
}
