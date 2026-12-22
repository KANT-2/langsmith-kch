"use client";
// 05-06 분쟁 경로 상세 안내. GET /api/cases/{id}/dispute-routes. 가능한 경로만 단계와 연락처를 보여 준다.
import { useEffect, useState } from "react";
import { p0b, type DisputeRoutes } from "@/lib/api";

export function DisputeRoutes({ caseId }: { caseId: string }) {
  const [d, setD] = useState<DisputeRoutes | null>(null);
  const [gone, setGone] = useState(false);
  useEffect(() => {
    const ac = new AbortController();
    p0b.disputeRoutes(caseId, ac.signal).then(setD).catch((e) => {
      if (!(e instanceof DOMException && e.name === "AbortError")) setGone(true);
    });
    return () => ac.abort();
  }, [caseId]);
  if (gone || !d) return null;
  if (d.settled) return <p className="cap mt-12">이용권이 해결돼서 분쟁 경로 안내를 멈췄어요.</p>;
  const open = d.routes.filter((r) => r.available);
  const closed = d.routes.filter((r) => !r.available);
  if (!open.length && !closed.length) return null;
  return <section className="mt-16" aria-label="분쟁 경로 안내">
    <h3 className="sj-subtitle">다음에 쓸 수 있는 분쟁 경로</h3>
    <div className="stack mt-8" style={{ gap: 10 }}>
      {open.map((r) => <details key={r.route} className="card tight">
        <summary style={{ cursor: "pointer" }}><b style={{ fontSize: 15 }}>{r.title}</b>{r.already_filed ? " · 이미 진행함" : ""}</summary>
        <p className="cap mt-8">근거 · {r.basis.join(" / ")}</p>
        <ol className="cap mt-8" style={{ paddingLeft: 18 }}>{r.steps.map((s) => <li key={s.step}><b>{s.title}</b> — {s.detail}</li>)}</ol>
        {r.contacts.length > 0 && <p className="cap mt-8">연락처 · {r.contacts.map((c) => `${c.name} ${c.number}`).join(", ")}</p>}
        {r.required_docs.length > 0 && <p className="cap mt-4">준비할 자료 · {r.required_docs.join(", ")}</p>}
        {r.note && <p className="cap mt-4">{r.note}</p>}
      </details>)}
      {closed.map((r) => <p key={r.route} className="cap"><b>{r.title}</b> · {r.unavailable_reason ?? "지금은 쓸 수 없어요"}</p>)}
    </div>
  </section>;
}
