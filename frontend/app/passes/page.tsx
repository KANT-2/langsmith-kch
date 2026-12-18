"use client";
import { useEffect, useState } from "react";
import { Banner, Button, DataTable, SectionHeader } from "@/components/ui";
import { ProductShell } from "@/components/product-shell";
import { api, errorMessage } from "@/lib/api";
import type { Pass } from "@/lib/types";
export default function Passes() {
  const [passes, setPasses] = useState<Pass[]>([]);
  const [error, setError] = useState(""); const [loading, setLoading] = useState(true);
  useEffect(() => { const abort = new AbortController(); api.passes(abort.signal).then(setPasses).catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); }).finally(() => { if (!abort.signal.aborted) setLoading(false); }); return () => abort.abort(); }, []);
  return <ProductShell current="/passes"><SectionHeader level="display" eyebrow="02 / 내 약속" title="계약과 이용 기록을 확인해요" />
    {loading ? <p role="status">이용권을 불러오고 있어요.</p> : error ? <Banner title={error}><Button onClick={() => window.location.reload()}>다시 불러오기</Button></Banner> : <DataTable rows={passes} rowKey={(p) => p.pass_id} empty="등록된 이용권이 없어요." columns={[
      { key: "member", header: "사용자", render: (p) => p.member.display_name }, { key: "pass", header: "이용권", render: (p) => `${p.business.name} · ${p.contract.product_name}` },
      { key: "usage", header: "이용 기록", render: (p) => `${p.usage.used_sessions ?? "미확인"} / ${p.contract.total_sessions ?? "미확인"}회` },
      { key: "payment", header: "납부 기록", render: (p) => { const i = p.payment.installment; return i ? `${i.months}개월 할부 · ${i.paid_count === i.months ? "완납" : `${i.paid_count}회 납부`}` : "일시 납부"; } }]} />}
  </ProductShell>;
}
