"use client";
// G3 알림함 (v1.5). GET /api/notifications, 열면 POST /read. 서버가 Personal·알림 정책을 통과한 것만 돌려줘요.
// 미루기: POST /api/notifications/{id}/snooze (user_snooze, 7일) · 다시 보기: DELETE …/snooze. 미뤄 둔 목록은 GET /api/notifications/queue.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Failed, Loading, useAction, useServer } from "@/components/td/state";
import { Dec, Face, Guard } from "@/components/td/ui";
import { errorMessage, v15, wave, type Notification } from "@/lib/api";
import { targetHref, untilLabel } from "@/lib/notify";

type Snoozed = { notification_id: string; defer_until: string; title?: string; body?: string };
type Data = { items: Notification[]; snoozed: Snoozed[] };

export default function Notifications() {
  const router = useRouter();
  const { data, error, reload } = useServer<Data>(async (signal) => {
    const [r, q] = await Promise.all([v15.notifications(signal), wave.snoozed(signal).catch(() => ({ active: [] }))]);
    return { items: r.items, snoozed: q.active.filter((x) => x.reason === "user_snooze") };
  });
  const { busy, run } = useAction();
  const [f, setF] = useState<"all" | "action" | "confirm">("all");
  const [msg, setMsg] = useState("");
  const [fail, setFail] = useState("");
  async function open(n: Notification) {
    const href = targetHref(n.target);
    if (!n.read) await v15.read(n.notification_id).catch(() => {});
    if (href) router.push(href); else reload();
  }
  const act = (key: string, job: () => Promise<string>) => { setMsg(""); setFail(""); return run(key, async () => {
    try { setMsg(await job()); reload(); } catch (e) { setFail(errorMessage(e)); }
  }); };
  const snooze = (n: Notification) => act(`s-${n.notification_id}`, async () => {
    const r = await wave.snooze(n.notification_id, 7);
    return `${untilLabel(r.defer_until)} 알림함에서 숨겨 둘게요.`;
  });
  const unsnooze = (s: Snoozed) => act(`u-${s.notification_id}`, async () => { await wave.unsnooze(s.notification_id); return "알림함에 다시 보여 드릴게요."; });

  const settings = <Link className="ib" href="/settings" aria-label="알림 설정"><TdIcon name="sliders" /></Link>;
  return <ProductShell current="/" back="/" title="알림함" action={settings}>
    {msg && <Guard icon="check">{msg}</Guard>}
    {fail && <div className="td-err mt-12" role="alert">{fail}</div>}
    {error ? <Failed message={error} onRetry={reload} /> : !data ? <Loading>알림을 불러오고 있어요.</Loading> : <>
      <div className="filters" role="group" aria-label="알림 거르기">
        {([["all", "전체"], ["action", "알림"], ["confirm", "확인 필요"]] as const).map(([v, l]) => <button key={v} type="button" aria-pressed={f === v} onClick={() => setF(v)}>{l}</button>)}
      </div>
      {data.items.length ? <div className="list mt-12">{data.items.filter((n) => f === "all" || (f === "confirm") === (n.kind === "confirm")).map((n) => <div key={n.notification_id} className="li" style={{ alignItems: "flex-start" }}>
        <span className={`ico ${n.kind === "confirm" ? "amber" : n.code === "N20" ? "coral" : ""}`}><TdIcon name="bell" /></span>
        <button type="button" className="tx" style={{ textAlign: "left" }} onClick={() => open(n)}>
          <b>{n.title}{!n.read && <i style={{ display: "inline-block", width: 7, height: 7, borderRadius: "50%", background: "var(--coral)", verticalAlign: "middle", marginLeft: 6 }} aria-label="안 읽음" />}</b>
          <span>{n.body}</span>
          <span className="srow" style={{ marginTop: 6 }}>{n.kind === "confirm" ? <Dec d="HOLD" /> : <span className="pg P1" title={n.code}>{n.kind === "action" ? "꼭 확인" : "안내"}</span>}<span className="cap">{new Date(n.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}</span></span>
        </button>
        <span className="end" style={{ flexDirection: "column", alignItems: "flex-end", gap: 8 }}>
          <button type="button" className="btn xs sec" disabled={!!busy} aria-label={`${n.title} 7일 미루기`} onClick={() => snooze(n)}>{busy === `s-${n.notification_id}` ? "미루는 중…" : "7일 미루기"}</button>
        </span>
      </div>)}</div> : <div className="state"><Face k="E11" /><h2>알림이 없어요</h2><p>알릴 일이 생기면 여기에 모아 둘게요.<br />조용히 지나간 일은 처리 기록에 남아요.</p></div>}
      {data.snoozed.length > 0 && <>
        <p className="cap" style={{ fontWeight: 700, margin: "24px 4px 8px" }}>미뤄 둔 알림 {data.snoozed.length}개</p>
        <div className="set">{data.snoozed.map((s) => <div key={s.notification_id} className="sr2"><span className="tx"><b>{s.title ?? "미뤄 둔 알림"}</b><span>{untilLabel(s.defer_until)} 숨겨 둠</span></span>
          <button type="button" className="btn xs sec" disabled={!!busy} onClick={() => unsnooze(s)}>{busy === `u-${s.notification_id}` ? "되돌리는 중…" : "다시 보기"}</button></div>)}</div>
      </>}
      {/* 알림이 0개면 "왜 이 알림을…"이 맞지 않아서, 조용히 지나간 일을 보러 가는 말로 바꿔요 */}
      <Link className="agent-strip mt-16" href="/records"><TdIcon name={data.items.length ? "help" : "record"} /><span>{data.items.length
        ? <><b>왜 이 알림을 보냈는지</b> 처리 기록에서 판단 근거를 볼 수 있어요</>
        : <><b>조용히 지나간 일 보기</b> 알리지 않은 판단도 처리 기록에 남아 있어요</>}</span><TdIcon name="right" /></Link>
    </>}
  </ProductShell>;
}
