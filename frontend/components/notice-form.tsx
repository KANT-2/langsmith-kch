"use client";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Banner, Button, Dropdown, TextArea } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { Pass } from "@/lib/types";
import { NOTICE_SOURCES, sourceHint, sourceTrust, type NoticeSource } from "@/lib/notice-source";
export function NoticeForm({ correctsNoticeId, passId }: { correctsNoticeId?: string; passId?: string }) {
  const router = useRouter();
  const [passes, setPasses] = useState<Pass[]>([]);
  const [selected, setSelected] = useState(passId || "");
  const [body, setBody] = useState("");
  const [source, setSource] = useState<NoticeSource | "">("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  const lock = useRef(false);
  useEffect(() => { const abort = new AbortController();
    api.passes(abort.signal).then((items) => { setPasses(items); setSelected((old) => old || items[0]?.pass_id || ""); })
      .catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); })
      .finally(() => { if (!abort.signal.aborted) setLoading(false); }); return () => abort.abort();
  }, [retry]);
  async function submit() {
    if (lock.current || !body.trim() || !selected || !source) return;
    lock.current = true; setPending(true); setError("");
    try { const result = await api.notice(selected, body.trim(), correctsNoticeId, sourceTrust(source)); router.push(`/cases/${encodeURIComponent(result.case_id)}`); }
    catch (e) { setError(errorMessage(e)); lock.current = false; setPending(false); }
  }
  return <section className="product-section" aria-label={correctsNoticeId ? "정정 공지 전달" : "공지 전달"}>
    {error && <Banner title={error}><Button variant="text" onClick={() => { setError(""); setLoading(true); setRetry((n) => n + 1); }}>이용권 다시 불러오기</Button></Banner>}
    {loading ? <p role="status">이용권을 불러오고 있어요.</p> : passes.length ? <>
      <Dropdown label="확인할 이용권" value={selected} onChange={setSelected} options={passes.filter((p) => !passId || p.pass_id === passId).map((p) => ({ value: p.pass_id, label: `${p.member.display_name} · ${p.contract.product_name}`, description: `${p.business.name} ${p.business.branch || ""}` }))} />
      <div className="product-section"><TextArea label={correctsNoticeId ? "정정 공지 원문" : "받은 공지 원문"} placeholder="센터에서 받은 공지를 그대로 붙여 넣어 주세요." value={body} onChange={(e) => setBody(e.target.value)} disabled={pending} maxLength={10000} /></div>
      <div className="product-section field" role="group" aria-labelledby="notice-source-label">
        <label id="notice-source-label">어디서 받은 공지인가요?</label>
        <div className="seg seg-2" id="notice-source">
          {NOTICE_SOURCES.map((o) => <button key={o.value} type="button" aria-pressed={source === o.value} disabled={pending} onClick={() => setSource(o.value)}>{o.label}</button>)}
        </div>
        {source && <p className="notice-hint">{sourceHint(source)}</p>}
      </div>
      {/* 두 버튼이 붙어 보이지 않게 세로로 나누고, 연습용 버튼도 버튼 모양(테두리)으로 보여요. */}
      <div className="notice-actions">
        {!correctsNoticeId && <Button variant="outline" size="sm" disabled={pending || !!body} onClick={() => setBody("A필라테스 연남점은 12월 15일부로 운영을 종료합니다.")}>연습용 공지 채우기</Button>}
        <Button block onClick={submit} disabled={pending || !selected || !body.trim() || !source}>{pending ? "공지를 전달하고 있어요…" : correctsNoticeId ? "정정 공지 확인하기" : "내 이용권과 대조하기"}</Button>
        {!pending && (!body.trim() || !source) && <p className="notice-hint">{!body.trim() ? "공지 원문을 넣으면 내 이용권과 대조할 수 있어요." : sourceHint("")}</p>}
      </div>
    </> : <p>등록된 이용권이 없어요. 약속이 등록되면 소식을 확인할 수 있어요.</p>}
  </section>;
}
