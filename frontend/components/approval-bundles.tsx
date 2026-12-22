"use client";
// 04-09 승인 요청 묶음 검토 — 여러 요청서를 한 화면에 모아 보여 주지만 승인은 요청서마다 따로 눌러야 한다 (일괄 승인 없음).
import Link from "next/link";
import { useEffect, useState } from "react";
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
  return <section className="card tight mt-16" aria-label="승인 대기 요청서 묶음">
    <h3 style={{ fontSize: 16 }}>승인 대기 요청서</h3>
    <p className="cap mt-8">{active[0].review_note}</p>
    <div className="stack mt-8" style={{ gap: 10 }}>
      {active.map((b) => <div key={b.bundle_id}>
        <p className="cap">{b.kind === "goal" ? "맡긴 일 요청서" : "사건 요청서"} · 준비됨 {b.counts.ready}/{b.counts.total}</p>
        {b.drafts.filter((d) => d.status === "pending_approval").map((d) => <p key={d.draft_id} className="sub mt-4">
          <Link href={`/cases/${encodeURIComponent(d.case_id)}`}>{ROUTE[d.route] ?? d.route} · {d.title}</Link>{d.ready ? "" : " · 아직 준비 안 됨"}
        </p>)}
      </div>)}
    </div>
  </section>;
}
