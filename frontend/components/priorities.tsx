"use client";
// N05 먼저 챙길 일: GET /api/priorities. 이용권·차용·열린 사건을 이유와 함께 한 줄로. 숨기지 않아요.
import Link from "next/link";
import { useEffect, useState } from "react";
import { request } from "@/lib/api";

type P = { kind: "pass_goal" | "loan_goal" | "case"; id: string; rank: number; why: string[] };
const LABEL = { pass_goal: "이용권 맡긴 일", loan_goal: "빌려준 돈 맡긴 일", case: "확인할 사건" } as const;
const href = (x: P) => x.kind === "pass_goal" ? `/goals/${encodeURIComponent(x.id)}` : x.kind === "case" ? `/cases/${encodeURIComponent(x.id)}` : "/passes";

export function Priorities() {
  const [items, setItems] = useState<P[] | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    request<P[]>("/api/priorities", { signal: ac.signal }).then(setItems).catch(() => setItems(null));
    return () => ac.abort();
  }, []);
  if (!items || items.length < 2) return null;
  return <section className="card tight mt-12" aria-label="먼저 챙길 일">
    <h3 style={{ fontSize: 15 }}>먼저 챙길 일</h3>
    <ol className="cap" style={{ paddingLeft: 18, marginTop: 8 }}>
      {items.slice(0, 5).map((x) => <li key={x.kind + x.id}><Link href={href(x)}>{LABEL[x.kind]}</Link> · {x.why.join(" · ") || "기다리는 중"}</li>)}
    </ol>
    {items.length > 5 && <p className="cap">외 {items.length - 5}건도 그대로 챙기고 있어요.</p>}
  </section>;
}
