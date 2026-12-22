"use client";
// 02-08 선결제 전 체크리스트 — 결제 전에 확인할 항목을 질문과 이유로 보여 준다. GET /api/prepay/checklist.
import { useEffect, useState } from "react";
import { p0b } from "@/lib/api";

type Item = { id: string; required: boolean; question: string; why: string };

export function PrepayChecklist({ price }: { price?: number }) {
  const [d, setD] = useState<{ count: number; items: Item[]; note: string } | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    p0b.prepayChecklist(price ? { price } : {}, ac.signal).then(setD).catch(() => setD(null));
    return () => ac.abort();
  }, [price]);
  if (!d) return null;
  return <details className="card tight mt-16">
    <summary style={{ cursor: "pointer" }}><b style={{ fontSize: 15 }}>결제 전에 확인할 것 {d.count}가지</b></summary>
    <ul className="cap mt-8" style={{ paddingLeft: 18 }}>{d.items.map((i) => <li key={i.id} style={{ marginTop: 6 }}>
      <b>{i.question}</b>{i.required ? "" : " (있으면 좋아요)"}<br />{i.why}
    </li>)}</ul>
    <p className="cap mt-8">{d.note}</p>
  </details>;
}
