"use client";
// G1 설정 (v1.5). 이름·기본 말투·조용한 시간·하루 알림 수는 GET·PATCH /api/personal/profile(버전 확인) 하나에 저장해요.
// 이름은 서버가 /api/profile 과 같은 값으로 맞춰요. 지금 적용 중인 값은 GET /api/notifications/settings 로 다시 읽어요.
// (PUT /api/notifications/settings 는 저장된 프로필이 있으면 쓰이지 않는 옛 설정이라 화면에서 부르지 않아요.)
// 계정·연결: GET /api/me, POST /api/auth/logout, GET /api/connectors/status, DELETE /api/connectors/{provider}.
import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Failed, Loading, useAction, useServer } from "@/components/td/state";
import { Fold, RowLink } from "@/components/td/flow";
import { Guard } from "@/components/td/ui";
import { ConnectionStatus } from "@/components/connection-status";
import { ApiError, errorMessage, wave, type ConnectorStatus, type Me, type NotificationSettings, type PersonalProfile, type ProfilePatch } from "@/lib/api";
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
  // 다른 화면에서 /settings#notify 로 들어오면 알림 묶음을 펼쳐 둬요.
  const openNotify = useSyncExternalStore(() => () => {}, () => window.location.hash === "#notify", () => false);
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
  if (error) return <ProductShell current="/" back="/" title="설정"><Failed message={error} onRetry={reload} /></ProductShell>;
  if (!data || !f || !saved) return <ProductShell current="/" back="/" title="설정"><Loading>설정을 불러오고 있어요.</Loading></ProductShell>;
  const p = data.p;
  const problem = formProblem(f);
  const overrides = Object.keys(data.eff?.effective.overrides ?? {}).length;
  const stub = data.conn?.oauth_mode === "stub";
  const google = data.conn?.connectors.find((c) => c.provider === "google");
  const setQuiet = (q: Partial<NotifyForm["quiet"]>) => setForm({ ...f, quiet: { ...f.quiet, ...q } });

  return <ProductShell current="/" back="/" title="설정">
    {msg && <Guard icon="check">{msg}</Guard>}
    {fail && <div className="td-err mt-12" role="alert">{fail}</div>}

    <section aria-labelledby="g-me"><h2 className="grp" id="g-me">내 정보</h2>
      <Fold title="부를 이름" sub={p.display_name ? `${p.display_name}님` : "아직 몰라요"}>
        <div className="field"><label htmlFor="nm">부를 이름</label><input id="nm" className="inp" maxLength={20} value={nameValue} disabled={!!busy} placeholder="예: 민지" onChange={(e) => setName(e.target.value)} />
          <p className="help">화면 인사에만 써요. 요청서와 알림에는 넣지 않아요.</p></div>
        <div className="btn-row mt-12">
          <button type="button" className="btn sec sm" disabled={!!busy || !p.display_name} onClick={() => save("name", { display_name: null }, "이름을 지웠어요.")}>이름 지우기</button>
          <button type="button" className="btn pri sm" disabled={!!busy || !nameValue.trim() || nameValue.trim() === p.display_name} onClick={() => save("name", { display_name: nameValue.trim() }, "이름을 저장했어요.")}>{busy === "name" ? "저장 중…" : "저장하기"}</button>
        </div></Fold>
      <div className="tgl"><span className="t"><b>{data.me?.authenticated ? `${data.me.user?.name ?? "로그인한 계정"}` : "로그인하지 않고 쓰는 중"}</b>
        <span>{data.me == null ? "계정 상태를 불러오지 못했어요." : data.me.authenticated ? `${data.me.user?.email ?? ""} · 로그아웃해도 기록은 계정에 남아요` : "24시간이 지나면 기록이 사라져요"}</span></span>
        {data.me?.authenticated ? <button type="button" className="btn xs sec" disabled={!!busy} onClick={logout}>{busy === "logout" ? "로그아웃 중…" : "로그아웃"}</button>
          : data.me ? <Link className="btn xs sec" href="/login">로그인</Link> : null}</div>
    </section>

    <section aria-labelledby="notify"><h2 className="grp" id="notify">챙기는 방식</h2>
      <Fold title="알림 받는 방식" sub={data.eff ? `${limitLabel(data.eff.effective.daily_notification_limit)} · 조용한 시간 ${quietLabel(data.eff.effective.quiet_hours)}` : "하루 알림 수와 조용한 시간"} open={openNotify}>
        <div className="tgl"><span className="t"><b>꼭 필요한 알림</b><span>운영 종료, 환불 예정일처럼 놓치면 안 되는 일은 조용한 시간에도 바로 알려요</span></span><span className="cap">항상 켜짐</span></div>
        {/* 브라우저 기본 목록 대신 디자인 시스템 드롭다운(열린 목록도 같은 모양) */}
        <div className="sj td-dd mt-16"><Dropdown label="다른 알림은 하루에 몇 번까지?" value={String(f.limit)} disabled={!!busy}
          options={Array.from({ length: 11 }, (_, n) => ({ value: String(n), label: limitLabel(n) }))}
          onChange={(v) => setForm({ ...f, limit: Number(v) })} /></div>
        <div className="tgl mt-8"><span className="t"><b id="qh-l">조용한 시간</b><span>{quietLabel(f.quiet)} · 이때 온 알림은 끝난 뒤에 보여 드려요</span></span>
          <button type="button" role="switch" className="switch" aria-checked={f.quiet.enabled} aria-labelledby="qh-l" disabled={!!busy} onClick={() => setQuiet({ enabled: !f.quiet.enabled })} /></div>
        {f.quiet.enabled && <div className="btn-row">
          <div className="field"><label htmlFor="qh-s">시작</label><input id="qh-s" type="time" className="inp" value={f.quiet.start} disabled={!!busy} onChange={(e) => setQuiet({ start: e.target.value })} /></div>
          <div className="field"><label htmlFor="qh-e">끝</label><input id="qh-e" type="time" className="inp" value={f.quiet.end} disabled={!!busy} onChange={(e) => setQuiet({ end: e.target.value })} /></div>
        </div>}
        <div className="field mt-16"><label>요청서와 메시지 말투</label><div className="seg" role="group" aria-label="기본 말투">
          {TONES.map((t) => <button key={t.value} type="button" aria-pressed={f.tone === t.value} disabled={!!busy} onClick={() => setForm({ ...f, tone: f.tone === t.value ? null : t.value })}>{t.label}</button>)}</div>
          <p className="help">{f.tone ? "꼭 필요한 알림은 말투와 상관없이 담백하게 보내요." : "고르지 않으면 기본 말투를 써요."}</p></div>
        {problem && <p className="help err mt-8" role="alert">{problem}</p>}
        <div className="btn-row mt-12">
          <button type="button" className="btn sec sm" disabled={!!busy || sameForm(f, saved)} onClick={() => setForm(null)}>되돌리기</button>
          <button type="button" className="btn pri sm" disabled={!!busy || !!problem || sameForm(f, saved)}
            onClick={() => save("notify", { default_tone: f.tone, quiet_hours: f.quiet, daily_notification_limit: f.limit }, "알림 설정을 저장했어요.")}>{busy === "notify" ? "저장 중…" : "알림 설정 저장"}</button>
        </div>
        {!sameForm(f, saved) && <p className="help mt-8" role="status">아직 저장하지 않았어요.</p>}
        {overrides > 0 && <p className="help mt-8">약속마다 따로 정한 알림 {overrides}건은 그대로 따라요.</p>}
        <p className="help mt-8">추천을 일주일에 몇 번 받을지 고르는 기능은 아직 준비 중이에요. 지금은 하루 알림 수로 조절할 수 있어요.</p>
      </Fold>
      <RecommendationSetting />
      <Fold title="떼돈 목소리" sub="답변과 브리핑을 소리로 들을 때"><VoiceSettings /><BrowserVoiceSettings /></Fold>
      <RowLink href="/notifications" title="알림함" sub="받은 알림과 미뤄 둔 알림" />
    </section>

    <section aria-labelledby="g-link"><h2 className="grp" id="g-link">연결</h2>
      <PushSettings />
      <div className="tgl"><span className="t"><b>Google 계정</b>
        <span>{data.conn == null ? "연결 상태를 불러오지 못했어요." : google?.connected ? google.needs_reauth ? "연결이 만료됐어요. 다시 연결해 주세요" : "연결됨 · 공지 메일과 일정을 읽기만 해요" : stub ? "서버 준비가 끝나면 연결할 수 있어요" : "연결 안 함"}</span></span>
        {google?.connected && !google.needs_reauth ? <button type="button" className="btn xs sec" disabled={!!busy} onClick={() => disconnect("google")}>{busy === "dc-google" ? "끊는 중…" : "연결 끊기"}</button> : <span className="cap">{google?.needs_reauth ? "만료" : stub ? "준비 중" : "연결 안 함"}</span>}</div>
      <ConnectionStatus conn={data.conn} stub={stub} />
      <p className="help mt-8">카카오톡 대화와 은행 계좌는 연결하지 않아요.</p>
    </section>

    <section aria-labelledby="g-priv"><h2 className="grp" id="g-priv">개인정보</h2>
      <RowLink href="/memory" title="기억하는 것" sub="내가 확인한 기억만 판단에 써요" />
      <Fold title="내 데이터 지우기" sub="약속, 사건, 기록을 모두 지워요"><p className="sub">홈이나 내 약속 화면 맨 아래의 ‘내 데이터 초기화’에서 지울 수 있어요. 지우기 전에 한 번 더 여쭤봐요.</p><Link className="link" href="/">홈으로 가기<TdIcon name="right" /></Link></Fold>
      <div className="tgl"><span className="t"><b className="dim">도움말 · 문의</b><span>자주 묻는 질문과 문의 남기기</span></span><span className="cap">준비 중</span></div>
    </section>

    <div className="folds"><Fold title="심사·팀용 화면" sub="떼돈이 어떻게 판단하는지 비교해 봐요">
      <RowLink href="/lab" title="판단 실험실" sub="같은 공지, 다른 결과" /><RowLink href="/design" title="디자인 시스템" sub="색, 글자, 공통 부품" /></Fold></div>
  </ProductShell>;
}
