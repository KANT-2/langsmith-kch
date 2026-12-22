"use client";
// 01-07 계약 버전 비교 — 버전이 2개 이상일 때만 최신 두 버전의 바뀐 필드·조항을 보여 준다.
import { useEffect, useState } from "react";
import { Fold } from "@/components/td/flow";
import { p0b } from "@/lib/api";
import { Dropdown } from "@/components/ui";

type Ver = { version: number; saved_at?: string | null; product_name?: string | null; price?: number | null };
type Diff = { field_changes?: { field: string; before: unknown; after: unknown }[]; clauses?: { added: unknown[]; removed: unknown[]; changed: unknown[]; unchanged: number; unpaired_note: string }; identical?: boolean };

export function ContractVersions({ passId }: { passId: string }) {
  const [versions, setVersions] = useState<Ver[]>([]);
  const [from, setFrom] = useState<number | null>(null);
  const [to, setTo] = useState<number | null>(null);
  const [diff, setDiff] = useState<Diff | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    p0b.versions(passId, ac.signal).then((r) => {
      const vs = r.versions;
      setVersions(vs);
      if (vs.length >= 2) {
        setFrom(vs[vs.length - 2].version);
        setTo(vs[vs.length - 1].version);
      }
    }).catch(() => setVersions([]));
    return () => ac.abort();
  }, [passId]);
  useEffect(() => {
    if (from == null || to == null) return;
    const ac = new AbortController();
    p0b.compareVersions(passId, from, to, ac.signal).then(setDiff).catch(() => setDiff(null));
    return () => ac.abort();
  }, [passId, from, to]);
  if (versions.length < 2) return null;
  return <Fold title="계약이 바뀐 내용" sub={`지금 ${versions[versions.length - 1].version}번째 판`}>
    <div className="sj td-dd btn-row mt-8">
      <Dropdown label="이전 판" value={String(from ?? "")} onChange={(v) => setFrom(Number(v))} options={versions.map((v) => ({ value: String(v.version), label: `${v.version}번째 판`, description: v.saved_at ? new Date(v.saved_at).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul" }) : undefined }))} />
      <Dropdown label="이후 판" value={String(to ?? "")} onChange={(v) => setTo(Number(v))} options={versions.map((v) => ({ value: String(v.version), label: `${v.version}번째 판`, description: v.saved_at ? new Date(v.saved_at).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul" }) : undefined }))} />
    </div>
    {from != null && to != null && from >= to && <p className="help err" role="alert">이전 판은 이후 판보다 앞선 판이어야 해요.</p>}
    {diff && <div className="cap mt-8">
      {diff.identical ? <p>두 버전의 계약 내용은 같아요.</p> : <>
        {(diff.field_changes ?? []).map((c) => <p key={c.field}>{c.field}: {String(c.before ?? "없음")} → {String(c.after ?? "없음")}</p>)}
        {diff.clauses && <p>조항 추가 {diff.clauses.added.length} · 삭제 {diff.clauses.removed.length} · 변경 {diff.clauses.changed.length} · 같음 {diff.clauses.unchanged}</p>}
        {diff.clauses && <p>{diff.clauses.unpaired_note}</p>}
      </>}
    </div>}
  </Fold>;
}
