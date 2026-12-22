"use client";
// 04-09 승인 요청 묶음 검토 — 여러 요청서를 한 화면에 모아 보여 주지만 승인은 요청서마다 따로 눌러야 한다 (일괄 승인 없음).
import { useEffect, useState } from "react";
import { RowLink } from "@/components/td/flow";
import { p0b, type ApprovalBundle } from "@/lib/api";

const ROUTE: Record<string, string> = { card_company: "카드사", business: "센터(사업자)", consumer_agency: "한국소비자원 1372", successor: "승계 업체", guarantor: "보증기관" };

export function ApprovalBundles() {
  const [bundles, setBundles] = useState<ApprovalBundle[] | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    p0b.approvalBundles(ac.signal).then((r) => setBundles(r.bundles)).catch(() => setBundles([]));
    return () => ac.abort();
  }, []);
  const active = (bundles ?? []).filter((b) => b.drafts.some((d) => d.status === "pending_approval"));
  if (!bundles) return null;
  if (!active.length) return null;
  return <section aria-label="승인 대기 요청서 묶음">
    <h2 className="lbl-s">승인을 기다리는 요청서</h2>
    {active.flatMap((b) => b.drafts.filter((d) => d.status === "pending_approval")).map((d) =>
      <RowLink key={d.draft_id} href={`/cases/${encodeURIComponent(d.case_id)}?view=drafts`} title={d.title} sub={`${ROUTE[d.route] ?? d.route}에 보낼 요청서${d.ready ? "" : " · 확인할 자료가 남았어요"}`} />)}
    <p className="help">한꺼번에 승인하지 않아요. 요청서마다 따로 보고 정해 주세요.</p>
  </section>;
}
