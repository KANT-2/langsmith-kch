"use client";
// 양도 점검 화면에서 진행 기록으로 들어가는 두 입구: 진행 중인 기록 보기 · 이 조건으로 시작하기.
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { RowLink } from "@/components/td/flow";
import { useAction } from "@/components/td/state";
import { ApiError, type Failure } from "@/lib/api";
import { dealError, deals } from "@/lib/transfer-deal";

export function DealsLink() {
  const [count, setCount] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    deals.list(abort.signal).then((r) => { if (!abort.signal.aborted) setCount(r.count); }).catch(() => {});
    return () => abort.abort();
  }, []);
  return count ? <RowLink href="/transfers/deal" title="내 양도 진행 기록" sub={`${count}건 · 어디까지 했는지 이어서 봐요`} /> : null;
}

export function StartDeal({ pass, listing }: { pass: string | null; listing: string | null }) {
  const router = useRouter();
  const { busy, run } = useAction();
  const [error, setError] = useState("");
  if (!pass && !listing) return null;
  const open = (id: string) => router.push(`/transfers/deal?id=${encodeURIComponent(id)}`);
  const start = () => run("start", async () => {
    setError("");
    try { open((await deals.start(pass ? { pass_id: pass } : { listing_id: listing! })).deal_id); }
    catch (e) {
      // 이미 진행 중이거나 마친 기록이 있으면 새로 만들지 않고 그 기록을 열어요.
      const existing = e instanceof ApiError && e.status === 409 ? (e.data as Failure & { deal_id?: string }).deal_id : undefined;
      if (existing) open(existing); else setError(dealError(e));
    }
  });
  return <>
    <button type="button" className="btn pri" disabled={!!busy} onClick={start}>{busy ? "준비하고 있어요" : "진행 기록 시작하기"}</button>
    {error && <p className="td-err" role="alert">{error}</p>}
  </>;
}
