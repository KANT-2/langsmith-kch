"use client";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Banner, Button, Dropdown, TextArea } from "@/components/ui";
import { api, errorMessage, type NoticeSource } from "@/lib/api";
import type { Pass } from "@/lib/types";
export function NoticeForm({ correctsNoticeId, passId }: { correctsNoticeId?: string; passId?: string }) {
  const router = useRouter();
  const [passes, setPasses] = useState<Pass[]>([]);
  const [selected, setSelected] = useState(passId || "");
  const [body, setBody] = useState("");
  // 붙여 넣은 글은 스스로 출처를 증명하지 못해서, 사용자가 어디서 받았는지 직접 골라요. 고르기 전에는 보낼 수 없어요.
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
    try { const result = await api.notice(selected, body.trim(), correctsNoticeId, source); router.push(`/cases/${encodeURIComponent(result.case_id)}`); }
    catch (e) { setError(errorMessage(e)); lock.current = false; setPending(false); }
  }
  return <section className="product-section" aria-label={correctsNoticeId ? "정정 공지 전달" : "공지 전달"}>
    {error && <Banner title={error}><Button variant="text" onClick={() => { setError(""); setLoading(true); setRetry((n) => n + 1); }}>이용권 다시 불러오기</Button></Banner>}
    {loading ? <p role="status">이용권을 불러오고 있어요.</p> : passes.length ? <>
      <Dropdown label="확인할 이용권" value={selected} onChange={setSelected} options={passes.filter((p) => !passId || p.pass_id === passId).map((p) => ({ value: p.pass_id, label: `${p.member.display_name} · ${p.contract.product_name}`, description: `${p.business.name} ${p.business.branch || ""}` }))} />
      <div className="product-section"><TextArea label={correctsNoticeId ? "정정 공지 원문" : "받은 공지 원문"} placeholder="센터에서 받은 공지를 그대로 붙여 넣어 주세요." value={body} onChange={(e) => setBody(e.target.value)} disabled={pending} maxLength={10000} /></div>
      <div className="product-section"><Dropdown label="공지 출처" value={source} onChange={(v) => setSource(v as NoticeSource | "")} options={[
        { value: "", label: "어디서 받은 공지인지 골라 주세요" },
        { value: "official", label: "센터 공식 공지", description: "센터 앱·홈페이지·공식 SNS에 올라온 글" },
        { value: "sms", label: "센터가 보낸 문자·알림톡", description: "내 휴대폰으로 센터에서 직접 받은 메시지" },
        { value: "community", label: "커뮤니티·지인에게 들음", description: "카페·단톡방·지인 이야기. 공식 확인 전이라 알림 없이 보류해요" },
      ]} /></div>
      {!correctsNoticeId && <Button variant="text" disabled={pending || !!body} onClick={() => setBody("A필라테스 연남점은 12월 15일부로 운영을 종료합니다.")}>연습용 공지 채우기</Button>}
      <Button onClick={submit} disabled={pending || !selected || !body.trim() || !source}>{pending ? "공지를 전달하고 있어요…" : correctsNoticeId ? "정정 공지 확인하기" : "내 이용권과 대조하기"}</Button>
    </> : <p>등록된 이용권이 없어요. 약속이 등록되면 소식을 확인할 수 있어요.</p>}
  </section>;
}
