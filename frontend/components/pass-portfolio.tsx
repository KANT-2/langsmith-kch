"use client";
// P0-04 여러 이용권 통합 최적화 — GET /api/award/pass-portfolio.
// 우선순위는 기존 N05 엔진 결과를 그대로 쓰고, Calendar 실제 연결과 ICS 초안을 구분해 보여 준다.
import { useEffect, useState } from "react";
import { Chip } from "@/components/td/ui";
import { award, type PassPortfolio } from "@/lib/api";
import { calendarSourceLabel, downloadIcs, icsFileName, wonKrw } from "@/lib/award";

export function PassPortfolio() {
  const [d, setD] = useState<PassPortfolio | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    award.portfolio(ac.signal).then(setD).catch(() => setD(null));
    return () => ac.abort();
  }, []);
  if (!d || d.pass_count < 2) return null;
  const real = d.calendar.source === "google_calendar";
  return (
    <section className="card tight mt-16" aria-label="여러 이용권 통합 최적화">
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <h2 style={{ fontSize: 16 }}>이용권 한꺼번에 보기</h2>
        <Chip tone={real ? "forest" : "line"} sm>{calendarSourceLabel(d.calendar.source)}</Chip>
      </div>
      <p className="cap mt-4">{d.note}</p>
      <ol className="stack mt-8" style={{ paddingLeft: 18, gap: 8 }}>
        {d.passes.map((p) => (
          <li key={p.pass_id}>
            <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "baseline" }}>
              <b style={{ fontSize: 14 }}>{p.recommended_order}. {p.business.name} {p.business.branch ?? ""} {p.product_name}</b>
              {p.first_to_watch && <Chip tone="coral" sm>먼저 챙길 이용권</Chip>}
              <span className="cap">{p.expires_on ? `만료 ${p.expires_on}` : "만료일 미확인"}</span>
              <span className="cap">남은 {p.remaining_sessions ?? "?"}회 · {wonKrw(p.unused_value)}</span>
            </div>
            {p.why.length > 0 && <p className="cap">{p.why.join(" · ")}</p>}
            {p.conflicts.filter((c) => c.type !== "expiry_collision").map((c, i) => (
              <p key={i} className="cap" style={{ color: "var(--red)" }}>위험 · {c.message}</p>
            ))}
            <details className="mt-4">
              <summary className="cap" style={{ cursor: "pointer" }}>대안 (휴회·연장·환불) 보기</summary>
              <ul className="cap" style={{ paddingLeft: 18 }}>
                {p.alternatives.map((a) => (
                  <li key={a.kind}>
                    <b>{a.label}</b> · {a.contract_clause_found ? "계약서 조항 있음" : "계약서 조항 못 찾음"}
                    {a.estimated_value != null ? ` · 단순 환산 ${wonKrw(a.estimated_value)}` : ""} — {a.note}
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ol>
      {d.conflicts.filter((c) => c.type === "expiry_collision").map((c, i) => (
        <p key={i} className="cap mt-8" style={{ color: "var(--red)" }}>일정 충돌 · {c.message}</p>
      ))}
      <p className="cap mt-8">{d.calendar.note}</p>
      {d.ics_drafts.length > 0 && (
        <div className="mt-8">
          <p className="cap" style={{ fontWeight: 700 }}>캘린더 초안(.ics) — 직접 저장해야 해요 (자동 등록 안 함)</p>
          <div className="btn-row mt-4">
            {d.ics_drafts.slice(0, 4).map((x) => (
              <button key={x.uid} type="button" className="btn sec sm"
                onClick={() => downloadIcs(icsFileName(x.pass_id, x.kind, x.date), x.ics)}>
                {x.date} {x.label} 초안
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
