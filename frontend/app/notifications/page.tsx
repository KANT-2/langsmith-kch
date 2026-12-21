"use client";
// G3 알림함 (v1.5). GET /api/notifications, 열면 POST /read. 서버가 Personal·알림 정책을 통과한 것만 돌려줘요.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Dec, Face } from "@/components/td/ui";
import { errorMessage, v15, type Notification } from "@/lib/api";

export default function Notifications() {
  const router = useRouter();
  const [items, setItems] = useState<Notification[] | null>(null);
  const [error, setError] = useState("");
  const [f, setF] = useState<"all" | "action" | "confirm">("all");
  useEffect(() => {
    const abort = new AbortController();
    v15.notifications(abort.signal).then((r) => { if (!abort.signal.aborted) setItems(r.items); }).catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, []);
  async function open(n: Notification) {
    if (!n.read) await v15.read(n.notification_id).catch(() => {});
    router.push(n.target.type === "case" ? `/cases/${encodeURIComponent(n.target.case_id)}` : `/loans/${encodeURIComponent(n.target.loan_id)}`);
  }
  const settings = <Link className="ib" href="/settings" aria-label="알림 설정"><TdIcon name="sliders" /></Link>;
  return <ProductShell current="/" back="/" title="알림함" action={settings}>
    {error ? <div className="td-err" role="alert">{error}</div> : !items ? <p className="sub" role="status">알림을 불러오고 있어요.</p> : <>
      <div className="filters" role="group" aria-label="알림 거르기">
        {([["all", "전체"], ["action", "알림"], ["confirm", "확인 필요"]] as const).map(([v, l]) => <button key={v} type="button" aria-pressed={f === v} onClick={() => setF(v)}>{l}</button>)}
      </div>
      {items.length ? <div className="list mt-12">{items.filter((n) => f === "all" || n.kind === f).map((n) => <button key={n.notification_id} type="button" className="li" onClick={() => open(n)}>
        <span className={`ico ${n.kind === "confirm" ? "amber" : n.code === "N20" ? "coral" : ""}`}><TdIcon name="bell" /></span>
        <span className="tx"><b>{n.title}{!n.read && <i style={{ display: "inline-block", width: 7, height: 7, borderRadius: "50%", background: "var(--coral)", verticalAlign: "middle", marginLeft: 6 }} aria-label="안 읽음" />}</b>
          <span>{n.body}</span>
          <span className="srow" style={{ marginTop: 6 }}>{n.kind === "confirm" ? <Dec d="HOLD" /> : <span className="pg P1">{n.code}</span>}<span className="cap">{new Date(n.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}</span></span></span>
        <span className="end"><TdIcon name="right" /></span>
      </button>)}</div> : <div className="state"><Face k="E11" /><h2>알림이 없어요</h2><p>알릴 일이 생기면 여기에 모아 둘게요. 조용히 지나간 일은 처리 기록에 남아요.</p></div>}
      <Link className="agent-strip mt-16" href="/records"><TdIcon name="help" /><span><b>왜 이 알림을 보냈는지</b> 처리 기록에서 판단 근거를 볼 수 있어요</span><TdIcon name="right" /></Link>
    </>}
  </ProductShell>;
}
