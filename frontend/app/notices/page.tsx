"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { NoticeForm } from "@/components/notice-form";
import { ProductShell } from "@/components/product-shell";
import { SectionHeader } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { recentIds, recordLabel } from "@/lib/inbox";
import type { Record as Log } from "@/lib/types";

export default function Notices() {
  const [records, setRecords] = useState<Log[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    api.records(signal).then(setRecords).catch(e => { if (!signal.aborted) setError(errorMessage(e)); });
    return () => controller.abort();
  }, []);
  return <ProductShell current="/notices">
    <SectionHeader level="display" eyebrow="받은 소식" title="새 공지를 전달해 주세요" lead="공지 원문은 판단을 위한 자료로만 확인해요." />
    <div className="notice-layout">
      <div className="notice-card"><NoticeForm /></div>
      <section><h2 className="sj-title">전달한 소식</h2>
        {error ? <p role="alert">{error}</p> : !records ? <p role="status">소식을 불러오고 있어요.</p> :
          !recentIds(records).length ? <p className="promise-empty">아직 전달한 소식이 없어요.</p> :
          recentIds(records).map(id => {
            const log = records.find(r => r.case_id === id && r.kind === "decided") ?? records.find(r => r.case_id === id)!;
            return <Link className="promise-row" key={id} href={`/cases/${encodeURIComponent(id)}`}>
              <span>{recordLabel(log)}</span><span aria-hidden="true">→</span>
            </Link>;
          })}
      </section>
    </div>
  </ProductShell>;
}
