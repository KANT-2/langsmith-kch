"use client";
// G1 설정 (v1.5). 부를 이름(O1)은 /api/profile 에 연결돼 있고, 알림 빈도·말투·조용한 시간·도움말은 API가 없어 미리보기예요.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Chip, Face, Guard } from "@/components/td/ui";
import { ApiError, errorMessage, v15, type Profile } from "@/lib/api";
import { BRAND } from "@/lib/brand";

export default function Settings() {
  const [p, setP] = useState<Profile | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const lock = useRef(false);
  useEffect(() => {
    const abort = new AbortController();
    v15.profile(abort.signal).then((x) => { if (!abort.signal.aborted) { setP(x); setName(x.display_name ?? ""); } }).catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, []);
  async function save(next: string | null) {
    if (lock.current || !p) return;
    lock.current = true; setBusy(true); setError(""); setMsg("");
    try { const x = await v15.saveProfile(next, p.profile_version); setP(x); setName(x.display_name ?? ""); setMsg(next ? "이름을 저장했어요." : "이름을 지웠어요."); }
    catch (e) {
      const detail = e instanceof ApiError && typeof e.data.detail === "string" ? e.data.detail : "";
      setError(detail || errorMessage(e));
    } finally { lock.current = false; setBusy(false); }
  }
  const soon = (t: string, s: string) => <div className="sr2" aria-disabled="true"><span className="tx"><b>{t} <Chip tone="amber" sm>준비 중</Chip></b><span>{s}</span></span><TdIcon name="right" /></div>;
  return <ProductShell current="/" back="/" title="설정">
    <div className="row" style={{ gap: 14, padding: "4px 2px 16px" }}>
      <span style={{ width: 60, height: 60, borderRadius: 20, background: "var(--mint-100)", overflow: "hidden", flex: "none", padding: 4 }}><Face k="E15" /></span>
      <div><b style={{ fontSize: 18 }}>{p?.display_name ? `${p.display_name}님` : "이름을 아직 몰라요"}</b><p className="sub">이름은 화면 인사에만 써요. 요청서·알림에는 넣지 않아요.</p></div>
    </div>
    <div className="field"><label htmlFor="nm">부를 이름</label><input id="nm" className="inp" maxLength={20} value={name} disabled={busy || !p} placeholder="예: 나경" onChange={(e) => setName(e.target.value)} /></div>
    <div className="btn-row mt-12">
      <button type="button" className="btn sec sm" disabled={busy || !p?.display_name} onClick={() => save(null)}>이름 지우기</button>
      <button type="button" className="btn pri sm" disabled={busy || !p || !name.trim() || name.trim() === p.display_name} onClick={() => save(name)}>{busy ? "저장 중…" : "저장하기"}</button>
    </div>
    {msg && <Guard icon="check">{msg}</Guard>}
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <p className="cap" style={{ fontWeight: 700, margin: "24px 4px 8px" }}>알림</p>
    <div className="set">
      <Link className="sr2" href="/notifications"><span className="tx"><b>알림함</b><span>받은 알림과 확인 요청</span></span><TdIcon name="right" /></Link>
      {soon("알림 빈도와 말투", "주 1·3·5회 · 담백하게 / 다정하게")}
      {soon("조용한 시간", "밤 9시 ~ 아침 9시")}
      {soon("알림 미리보기", "잠금화면 · 앱 안에서 어떻게 보이는지")}
    </div>
    <p className="cap" style={{ fontWeight: 700, margin: "20px 4px 8px" }}>{BRAND}</p>
    <div className="set">
      <Link className="sr2" href="/memory"><span className="tx"><b>기억하는 것</b><span>미리보기</span></span><TdIcon name="right" /></Link>
      <Link className="sr2" href="/design"><span className="tx"><b>디자인 시스템</b><span>v1.5 소프트 포레스트</span></span><TdIcon name="right" /></Link>
      {soon("도움말 · 문의", "자주 묻는 질문 · 문의 남기기")}
      {soon("데이터와 계정", "지금은 홈 아래 ‘내 데이터 초기화’로 지울 수 있어요")}
    </div>
  </ProductShell>;
}
