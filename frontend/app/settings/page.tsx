"use client";
// G1 설정 (v1.5). 이름·기본 말투·조용한 시간·하루 알림 수는 GET·PATCH /api/personal/profile(버전 확인) 하나에 저장해요.
// 이름은 서버가 /api/profile 과 같은 값으로 맞춰요. 지금 적용 중인 값은 GET /api/notifications/settings 로 다시 읽어요.
// (PUT /api/notifications/settings 는 저장된 프로필이 있으면 쓰이지 않는 옛 설정이라 화면에서 부르지 않아요.)
// 계정·연결: GET /api/me, POST /api/auth/logout, GET /api/connectors/status, DELETE /api/connectors/{provider}.
import Link from "next/link";
import { useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Failed, Loading, useAction, useServer } from "@/components/td/state";
import { Chip, Face, Guard } from "@/components/td/ui";
import { ConnectionStatus } from "@/components/connection-status";
import { ApiError, errorMessage, wave, type ConnectorStatus, type Me, type NotificationSettings, type PersonalProfile, type ProfilePatch } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { Dropdown } from "@/components/ui";
import { VoiceSettings } from "@/components/voice-settings";
import { BrowserVoiceSettings } from "@/components/browser-voice-settings";
import { RecommendationSetting } from "@/components/recommendation-setting";
import { PushSettings } from "@/components/push-settings";
import { TONES, formProblem, limitLabel, quietLabel, sameForm, toForm, type NotifyForm } from "@/lib/settings";

type Data = { p: PersonalProfile; eff: NotificationSettings | null; me: Me | null; conn: ConnectorStatus | null };

export default function Settings() {
  const { data, setData, error, reload } = useServer<Data>(async (signal) => {
    const [p, eff, me, conn] = await Promise.all([wave.personal(signal), wave.notificationSettings(signal).catch(() => null),
      wave.me(signal).catch(() => null), wave.connectors(signal).catch(() => null)]);
    return { p, eff, me, conn };
  });
  const { busy, run } = useAction();
  const [name, setName] = useState<string | null>(null);
  const [form, setForm] = useState<NotifyForm | null>(null);
  const [msg, setMsg] = useState("");
  const [fail, setFail] = useState("");
  const saved = data ? toForm(data.p) : null;
  const f = form ?? saved;
  const nameValue = name ?? data?.p.display_name ?? "";

  async function save(key: string, patch: ProfilePatch, done: string) {
    if (!data) return;
    setMsg(""); setFail("");
    await run(key, async () => {
      try {
        const p = await wave.savePersonal(patch, data.p.profile_version);
        const eff = await wave.notificationSettings().catch(() => data.eff);
        setData({ ...data, p, eff });
        setForm(null); setName(null); setMsg(done);
      } catch (e) {
        if (e instanceof ApiError && e.data.error === "stale" && e.data.latest) {
          setData({ ...data, p: e.data.latest as PersonalProfile });
          setFail("다른 곳에서 설정이 바뀌었어요. 최신 값을 불러왔으니 확인하고 다시 저장해 주세요.");
        } else {
          const detail = e instanceof ApiError && typeof e.data.detail === "string" && e.status === 422 ? e.data.detail : "";
          setFail(detail || errorMessage(e));
        }
      }
    });
  }
  async function logout() {
    setMsg(""); setFail("");
    await run("logout", async () => {
      try { await wave.logout(); window.location.replace("/"); } catch (e) { setFail(errorMessage(e)); }
    });
  }
  async function disconnect(provider: string) {
    if (!data) return;
    setMsg(""); setFail("");
    await run(`dc-${provider}`, async () => {
      try { await wave.disconnect(provider); setData({ ...data, conn: await wave.connectors().catch(() => data.conn) }); setMsg("연결을 끊었어요."); }
      catch (e) { setFail(errorMessage(e)); }
    });
  }
  const soon = (t: string, s: string) => <div className="sr2" aria-disabled="true"><span className="tx"><b>{t} <Chip tone="amber" sm>준비 중</Chip></b><span>{s}</span></span><TdIcon name="right" /></div>;
  const head = (t: string) => <p className="cap" style={{ fontWeight: 700, margin: "24px 4px 8px" }}>{t}</p>;

  if (error) return <ProductShell current="/" back="/" title="설정"><Failed message={error} onRetry={reload} /></ProductShell>;
  if (!data || !f || !saved) return <ProductShell current="/" back="/" title="설정"><Loading>설정을 불러오고 있어요.</Loading></ProductShell>;
  const p = data.p;
  const problem = formProblem(f);
  const overrides = Object.keys(data.eff?.effective.overrides ?? {}).length;
  const stub = data.conn?.oauth_mode === "stub";
  const google = data.conn?.connectors.find((c) => c.provider === "google");
  const setQuiet = (q: Partial<NotifyForm["quiet"]>) => setForm({ ...f, quiet: { ...f.quiet, ...q } });

  return <ProductShell current="/" back="/" title="설정">
    <div className="row" style={{ gap: 14, padding: "4px 2px 16px" }}>
      <span style={{ width: 60, height: 60, borderRadius: 20, background: "var(--mint-100)", overflow: "hidden", flex: "none", padding: 4 }}><Face k="E15" /></span>
      <div><b style={{ fontSize: 18 }}>{p.display_name ? `${p.display_name}님` : "이름을 아직 몰라요"}</b><p className="sub">이름은 화면 인사에만 써요. 요청서·알림에는 넣지 않아요.</p></div>
    </div>
    {msg && <Guard icon="check">{msg}</Guard>}
    {fail && <div className="td-err mt-12" role="alert">{fail}</div>}
    <div className="field mt-12"><label htmlFor="nm">부를 이름</label><input id="nm" className="inp" maxLength={20} value={nameValue} disabled={!!busy} placeholder="예: 민지" onChange={(e) => setName(e.target.value)} /></div>
    <div className="btn-row mt-12">
      <button type="button" className="btn sec sm" disabled={!!busy || !p.display_name} onClick={() => save("name", { display_name: null }, "이름을 지웠어요.")}>이름 지우기</button>
      <button type="button" className="btn pri sm" disabled={!!busy || !nameValue.trim() || nameValue.trim() === p.display_name} onClick={() => save("name", { display_name: nameValue.trim() }, "이름을 저장했어요.")}>{busy === "name" ? "저장 중…" : "저장하기"}</button>
    </div>

    {head("알림")}
    <div className="set">
      <Link className="sr2" href="/notifications"><span className="tx"><b>알림함</b><span>받은 알림과 확인 요청 · 미뤄 둔 알림</span></span><TdIcon name="right" /></Link>
    </div>
    <PushSettings />
    <div className="card tight mt-12">
      <div className="field"><label>문구 기본 말투</label><div className="seg" role="group" aria-label="기본 말투">
        {TONES.map((t) => <button key={t.value} type="button" aria-pressed={f.tone === t.value} disabled={!!busy} onClick={() => setForm({ ...f, tone: f.tone === t.value ? null : t.value })}>{t.label}</button>)}</div>
        <p className="help">{f.tone ? "요청서 추천 순서와 표현에만 써요. 위험 알림은 말투와 상관없이 담백하게 보내요." : "아직 정하지 않았어요. 고르지 않으면 기본 문구를 써요."}</p></div>
      <div className="row mt-16" style={{ gap: 10, alignItems: "center" }}>
        <button type="button" role="switch" className="switch" aria-checked={f.quiet.enabled} aria-labelledby="qh-l" disabled={!!busy} onClick={() => setQuiet({ enabled: !f.quiet.enabled })} />
        <span id="qh-l" style={{ fontWeight: 700, fontSize: 14 }}>조용한 시간 · {quietLabel(f.quiet)}</span>
      </div>
      {f.quiet.enabled && <div className="btn-row mt-12">
        <div className="field"><label htmlFor="qh-s">시작</label><input id="qh-s" type="time" className="inp" value={f.quiet.start} disabled={!!busy} onChange={(e) => setQuiet({ start: e.target.value })} /></div>
        <div className="field"><label htmlFor="qh-e">끝</label><input id="qh-e" type="time" className="inp" value={f.quiet.end} disabled={!!busy} onChange={(e) => setQuiet({ end: e.target.value })} /></div>
      </div>}
      <p className="help mt-8">조용한 시간에는 일반 알림을 아침으로 미뤄요. 운영 종료·환불 예정일 같은 위험 알림은 바로 보내요.</p>
      {/* 브라우저 기본 목록 대신 디자인 시스템 드롭다운(열린 목록도 같은 모양) */}
      <div className="sj td-dd mt-16"><Dropdown label="하루 알림 수 (일반 알림)" value={String(f.limit)} disabled={!!busy}
        options={Array.from({ length: 11 }, (_, n) => ({ value: String(n), label: limitLabel(n) }))}
        onChange={(v) => setForm({ ...f, limit: Number(v) })} /></div>
      {problem && <p className="help err mt-8" role="alert">{problem}</p>}
      <div className="btn-row mt-12">
        <button type="button" className="btn sec sm" disabled={!!busy || sameForm(f, saved)} onClick={() => setForm(null)}>되돌리기</button>
        <button type="button" className="btn pri sm" disabled={!!busy || !!problem || sameForm(f, saved)}
          onClick={() => save("notify", { default_tone: f.tone, quiet_hours: f.quiet, daily_notification_limit: f.limit }, "알림 설정을 저장했어요.")}>{busy === "notify" ? "저장 중…" : "알림 설정 저장"}</button>
      </div>
      {/* 위에서 바꾼 값과 아래 '지금 적용 중'이 다르게 보일 때, 저장 전이라서 그렇다는 걸 알려요 */}
      {!sameForm(f, saved) && <p className="help mt-8" role="status">아직 저장하지 않았어요. 저장하면 아래 ‘지금 적용 중’이 바뀌어요.</p>}
    </div>
    {data.eff && <p className="cap mt-12" style={{ padding: "0 4px", lineHeight: 1.6 }}>지금 적용 중 · {quietLabel(data.eff.effective.quiet_hours)} · {limitLabel(data.eff.effective.daily_notification_limit)}{overrides ? ` · 이용권별 설정 ${overrides}건은 따로 적용` : ""}</p>}
    <div className="set mt-12">{soon("알림 미리보기", "잠금화면 · 앱 안에서 어떻게 보이는지")}</div>
    <RecommendationSetting />

    {head("목소리")}
    <VoiceSettings />
    <BrowserVoiceSettings />

    {head("계정과 연결")}
    <div className="set">
      <div className="sr2"><span className="tx"><b>{data.me?.authenticated ? `${data.me.user?.name ?? "로그인한 계정"}` : "게스트로 쓰는 중"}</b>
        <span>{data.me == null ? "계정 상태를 불러오지 못했어요." : data.me.authenticated ? `${data.me.user?.email ?? ""} · 로그아웃해도 기록은 계정에 남아요` : "브라우저를 닫거나 24시간이 지나면 기록이 사라져요."}</span></span>
        {data.me?.authenticated ? <button type="button" className="btn xs sec" disabled={!!busy} onClick={logout}>{busy === "logout" ? "로그아웃 중…" : "로그아웃"}</button>
          : data.me ? <Link className="btn xs pri" href="/login">로그인</Link> : null}
      </div>
      <div className="sr2"><span className="tx"><b>Google 메일·캘린더·드라이브 (읽기 전용)</b>
        <span>{data.conn == null ? "연결 상태를 불러오지 못했어요." : google?.connected ? `연결됨 · ${google.needs_reauth ? "다시 로그인이 필요해요" : "공지 메일과 일정만 읽어요"}` : stub ? "연결 안 됨 · 서버에 Google 키가 없어 지금은 연결할 수 없어요" : "연결 안 됨"}</span></span>
        {google?.connected ? <button type="button" className="btn xs sec" disabled={!!busy} onClick={() => disconnect("google")}>{busy === "dc-google" ? "끊는 중…" : "연결 끊기"}</button> : <Chip tone="line" sm>연결 안 됨</Chip>}
      </div>
      <ConnectionStatus conn={data.conn} stub={stub} />
    </div>
    {stub && !data.me?.authenticated && <p className="cap mt-8" style={{ padding: "0 4px" }}>카카오·Google 로그인과 Google 연결은 서버에 앱 키를 넣어야 켜져요. 지금은 데모 모드라 게스트로 쓸 수 있어요.</p>}

    {head(BRAND)}
    <div className="set">
      <Link className="sr2" href="/memory"><span className="tx"><b>기억하는 것</b><span>확인한 기억만 판단에 써요</span></span><TdIcon name="right" /></Link>
      <Link className="sr2" href="/design"><span className="tx"><b>디자인 시스템</b><span>v1.5 소프트 포레스트</span></span><TdIcon name="right" /></Link>
      {soon("도움말 · 문의", "자주 묻는 질문 · 문의 남기기")}
      {soon("데이터와 계정", "지금은 홈 아래 ‘내 데이터 초기화’로 지울 수 있어요")}
    </div>
  </ProductShell>;
}
