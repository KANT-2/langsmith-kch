"use client";
// N07 출처별 주장 지도: GET /api/passes/{id}/source-claims. 공식(검증)·미검증을 나누고 충돌을 보여 준다.
import { useEffect, useState } from "react";
import { Fold } from "@/components/td/flow";
import { request } from "@/lib/api";

type Claim = { case_id: string; source_trust: string | null; claim: string | null; decision: string; superseded: boolean };
type Out = { claims: Claim[]; conflicts: { kind: string; claims: string[]; action: string }[] };
const TRUST: Record<string, string> = { official: "공식", sms: "공유 문자", community: "커뮤니티·소문" };
const CLAIM: Record<string, string> = { closure: "운영 종료", suspension: "휴업", transfer: "승계", rumor: "소문·전언", other: "기타" };

export function SourceClaims({ passId }: { passId: string }) {
  const [x, setX] = useState<Out | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    request<Out>(`/api/passes/${encodeURIComponent(passId)}/source-claims`, { signal: ac.signal }).then(setX).catch(() => setX(null));
    return () => ac.abort();
  }, [passId]);
  if (!x || x.claims.length === 0) return null;
  const live = x.claims.filter((c) => !c.superseded);
  return <Fold title="누가 뭐라고 했나요?" sub={x.conflicts.length ? "서로 엇갈리는 내용이 있어요" : `${live.length}건`} open={x.conflicts.length > 0}>
    <ul className="cap" style={{ paddingLeft: 18 }}>
      {live.map((c) => <li key={c.case_id}>{TRUST[c.source_trust ?? ""] ?? "출처 미상"} · {c.claim ? (CLAIM[c.claim] ?? c.claim) : "분류 전 보류(출처 확인 필요)"}</li>)}
    </ul>
    {x.conflicts.length ? x.conflicts.map((k) => <p key={k.kind} className="cap mt-8" role="note"><b>주장이 엇갈려요</b> · {k.action}</p>)
      : <p className="cap mt-8">출처끼리 엇갈리는 주장은 없어요. 미검증 소식은 판단 근거로 쓰지 않아요.</p>}
  </Fold>;
}
