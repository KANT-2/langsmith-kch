"use client";
// 조건부 18~20 범위 분리 — GET /api/award/conditional-scope. 구현하지 않은 것은 하지 않는다고 명시한다.
import { useEffect, useState } from "react";
import { Chip } from "@/components/td/ui";
import { award, type ConditionalScope } from "@/lib/api";
import { scopeStatusLabel } from "@/lib/award";

export function ConditionalScopeCard() {
  const [d, setD] = useState<ConditionalScope | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    award.conditionalScope(ac.signal).then(setD).catch(() => {});
    return () => ac.abort();
  }, []);
  if (!d) return null;
  return (
    <section className="card tight mt-16" aria-label="조건부 검토 범위 18~20">
      <h2 style={{ fontSize: 15 }}>조건부 검토 18~20 — 범위 분리</h2>
      <p className="cap mt-4">{d.note}</p>
      <div className="stack mt-8" style={{ gap: 8 }}>
        {d.items.map((x) => (
          <div key={x.id} className="card tight" style={{ margin: 0 }}>
            <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "baseline" }}>
              <b style={{ fontSize: 14 }}>{x.id}. {x.title}</b>
              <Chip tone={x.implemented ? "forest" : "line"} sm>{scopeStatusLabel(x.status)}</Chip>
            </div>
            <p className="cap mt-4">{x.summary}</p>
            {x.out_of_scope.length > 0 && <p className="cap mt-4">하지 않음 · {x.out_of_scope.join(" / ")}</p>}
            {x.in_scope.length > 0 && <p className="cap mt-4">제공 · {x.in_scope.join(" / ")}</p>}
          </div>
        ))}
      </div>
    </section>
  );
}
