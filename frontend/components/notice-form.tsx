"use client";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Banner, Button, Dropdown, TextArea } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { NOTICE_SOURCE_OPTIONS, noticeSourcePayload, type NoticeSourceChoice } from "@/lib/notice";
import type { Pass } from "@/lib/types";
export function NoticeForm({ correctsNoticeId, passId }: { correctsNoticeId?: string; passId?: string }) {
  const router = useRouter();
  const [passes, setPasses] = useState<Pass[]>([]);
  const [selected, setSelected] = useState(passId || "");
  const [body, setBody] = useState("");
  // 출처를 고르지 않으면(unknown) source_trust를 보내지 않아 서버가 HOLD(missing_notice_source)로 둔다.
  const [source, setSource] = useState<NoticeSourceChoice>("unknown");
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
    if (lock.current || !body.trim() || !selected) return;
    lock.current = true; setPending(true); setError("");
    try { const trust = noticeSourcePayload(source).source_trust; const result = await api.notice(selected, body.trim(), correctsNoticeId, trust); router.push(`/cases/${encodeURIComponent(result.case_id)}`); }
    catch (e) { setError(errorMessage(e)); lock.current = false; setPending(false); }
  }
  return <section className="product-section" aria-label={correctsNoticeId ? "정정 공지 전달" : "공지 전달"}>
    {error && <Banner title={error}><Button variant="text" onClick={() => { setError(""); setLoading(true); setRetry((n) => n + 1); }}>이용권 다시 불러오기</Button></Banner>}
    {loading ? <p role="status">이용권을 불러오고 있어요.</p> : passes.length ? <>
      <Dropdown label="확인할 이용권" value={selected} onChange={setSelected} options={passes.filter((p) => !passId || p.pass_id === passId).map((p) => ({ value: p.pass_id, label: `${p.member.display_name} · ${p.contract.product_name}`, description: `${p.business.name} ${p.business.branch || ""}` }))} />
      <div className="product-section"><TextArea label={correctsNoticeId ? "정정 공지 원문" : "받은 공지 원문"} placeholder="센터에서 받은 공지를 그대로 붙여 넣어 주세요." value={body} onChange={(e) => setBody(e.target.value)} disabled={pending} maxLength={10000} /></div>
      <Dropdown label="어디서 받은 공지인가요?" value={source} disabled={pending} onChange={(v) => setSource(v as NoticeSourceChoice)}
        options={NOTICE_SOURCE_OPTIONS.map((o) => ({ value: o.value, label: o.label, description: o.description }))} />
      <p className="notice-hint" style={{ margin: "8px 4px 0", textAlign: "left" }}>공식 출처가 확인되지 않으면(잘 모름·커뮤니티 글) 판단하지 않고 확인 보류로 남겨요. 센터 공식 안내를 고르면 대조를 이어가요.</p>
      {/* 두 버튼이 붙어 보이지 않게 세로로 나누고, 연습용 버튼도 버튼 모양(테두리)으로 보여요. */}
      <div className="notice-actions">
        {!correctsNoticeId && <Button variant="outline" size="sm" disabled={pending || !!body} onClick={() => setBody("A필라테스 연남점은 12월 15일부로 운영을 종료합니다.")}>연습용 공지 채우기</Button>}
        <Button block onClick={submit} disabled={pending || !selected || !body.trim()}>{pending ? "공지를 전달하고 있어요…" : correctsNoticeId ? "정정 공지 확인하기" : "내 이용권과 대조하기"}</Button>
        {!pending && !body.trim() && <p className="notice-hint">공지 원문을 넣으면 내 이용권과 대조할 수 있어요.</p>}
      </div>
    </> : <p>등록된 이용권이 없어요. 약속이 등록되면 소식을 확인할 수 있어요.</p>}
  </section>;
}
