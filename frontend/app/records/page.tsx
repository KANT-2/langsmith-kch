"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Banner, Button, Callout, DataTable, SectionHeader, Tabs, TabPanel } from "@/components/ui";
import { ProductShell } from "@/components/product-shell";
import { api, errorMessage } from "@/lib/api";
import { recordLabel } from "@/lib/inbox";
import { ROUTE_LABEL } from "@/lib/presentation";
import { MOCK_SEND_NOTICE } from "@/lib/copy";
import type { OutboxItem, Record as ProcessingRecord } from "@/lib/types";
export default function Records() {
  const [records, setRecords] = useState<ProcessingRecord[]>([]); const [outbox, setOutbox] = useState<OutboxItem[]>([]);
  const [tab, setTab] = useState("all"); const [error, setError] = useState(""); const [loading, setLoading] = useState(true);
  useEffect(() => { const abort = new AbortController(); Promise.all([api.records(abort.signal), api.outbox(abort.signal)]).then(([r, o]) => { setRecords(r.slice().reverse()); setOutbox(o.slice().reverse()); }).catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); }).finally(() => { if (!abort.signal.aborted) setLoading(false); }); return () => abort.abort(); }, []);
  return <ProductShell current="/records"><SectionHeader level="display" eyebrow="04 / 처리 기록" title="조용히 확인한 일도 남겨요" lead="알리지 않은 이유와 확인할 자료, 모의 발송 내역을 볼 수 있어요." />
    <Tabs id="records" label="기록 종류" value={tab} onChange={setTab} items={[{ value: "all", label: "전체 기록" }, { value: "outbox", label: "모의 발송함", count: outbox.length }]} />
    <TabPanel id="records" value={tab}>{loading ? <p role="status">기록을 불러오고 있어요.</p> : error ? <Banner title={error}><Button onClick={() => window.location.reload()}>다시 불러오기</Button></Banner> : tab === "all" ?
      <DataTable rows={records} rowKey={(r) => r.record_id} empty="아직 처리 기록이 없어요." columns={[
        { key: "at", header: "확인 시각", render: (r) => new Date(r.at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" }) }, { key: "message", header: "내용", render: recordLabel },
        { key: "case", header: "상세", render: (r) => r.case_id ? <Link className="sj-btn sj-btn--text" href={`/cases/${encodeURIComponent(r.case_id)}`}>내용 보기</Link> : "—" }]} /> : <>
      <div className="product-section"><Callout>{MOCK_SEND_NOTICE}</Callout></div><DataTable rows={outbox} rowKey={(r) => r.outbox_id} empty="모의 발송함에 저장된 요청서가 없어요." columns={[
        { key: "saved", header: "저장 시각", render: (r) => new Date(r.saved_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" }) }, { key: "draft", header: "요청서", render: (r) => ROUTE_LABEL[r.route] + " 요청서" }, { key: "status", header: "상태", render: () => "모의 발송함에 저장됨" }]} /></>}
    </TabPanel></ProductShell>;
}
