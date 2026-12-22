"use client";
// 조건부 18~20 범위 분리 — GET /api/award/conditional-scope. 만들지 않은 것은 만들지 않았다고 적어요. 심사용 /lab에만 있어요.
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
  return <section className="mt-24" aria-label="조건부 검토 범위 18~20">
    <h3 className="h-md">아직 만들지 않은 것 · 조건부 검토 18~20</h3>
    <p className="cap mt-8">{d.note}</p>
    {d.items.map((x) => <div key={x.id} className="ev mt-8">
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}><b>{x.id}. {x.title}</b><Chip tone={x.implemented ? "forest" : "line"}>{scopeStatusLabel(x.status)}</Chip></div>
      <p className="sub mt-8">{x.summary}</p>
      {x.in_scope.length > 0 && <p className="cap mt-8">제공 · {x.in_scope.join(" / ")}</p>}
      {x.out_of_scope.length > 0 && <p className="cap mt-8">하지 않음 · {x.out_of_scope.join(" / ")}</p>}
    </div>)}
  </section>;
}
