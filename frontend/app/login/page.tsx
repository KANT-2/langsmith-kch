"use client";
// 로그인 화면 (카카오 · Google). 탭바 없는 첫 화면이라 ProductShell 대신 같은 틀(.td-app · .td-col)만 써요.
// - 어떤 버튼을 실제로 켤지는 GET /api/auth/providers 로 서버에 물어요 (키 값은 오지 않아요).
// - Google: 서버에 GOOGLE_OAUTH_CLIENT_ID·SECRET이 있으면 /api/auth/google/login 으로 보내요.
//   키가 없으면(stub) 실제 계정으로 가지 않고 "준비 중 · 데모 모드" 시트를 띄워요.
// - 카카오: KAKAO_LOGIN_ENABLED=true 와 KAKAO_REST_API_KEY가 있으면 /api/auth/kakao/login 으로 보내요.
//   꺼져 있으면 "준비 중" 시트. 연결 방법은 docs/auth-social-login.md.
// - 어느 쪽이든 "로그인 없이 둘러보기"로 지금처럼 게스트 데모를 그대로 쓸 수 있어요.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Sheet } from "@/components/ui";
import { GoogleLoginButton, KakaoLoginButton } from "@/components/td/social-login";
import { Chip, Face, Guard } from "@/components/td/ui";
import { authProviders, kakaoLoginUrl, loginUrl, wave, type AuthProviders, type Me } from "@/lib/api";
import { BRAND } from "@/lib/brand";

type Provider = "kakao" | "google";
const NAME: Record<Provider, string> = { kakao: "카카오", google: "Google" };

export default function Login() {
  const [live, setLive] = useState<AuthProviders | null>(null); // 못 읽으면 둘 다 데모
  const [me, setMe] = useState<Me | null>(null);
  const [soon, setSoon] = useState<Provider | null>(null);
  const [going, setGoing] = useState<Provider | null>(null);
  const router = useRouter();

  useEffect(() => {
    const abort = new AbortController();
    authProviders(abort.signal).then(setLive).catch(() => { if (!abort.signal.aborted) setLive({ google: false, kakao: false, stub: true }); });
    wave.me(abort.signal).then(setMe).catch(() => {});
    return () => abort.abort();
  }, []);

  const demo = !!live && !live.google && !live.kakao;
  function start(p: Provider) {
    if (live?.[p]) { setGoing(p); window.location.assign(p === "kakao" ? kakaoLoginUrl : loginUrl); return; }
    setSoon(p);
  }

  return <div className="td td-app">
    <div className="td-col">
      <main id="main-content" className="body login">
        <div className="lg-top">
          <span className="wordmark lg-wm">{BRAND}<i /></span>
          {demo && <Chip tone="amber" sm>데모 모드</Chip>}
        </div>

        <div className="lg-hero">
          <span className="lg-ch bob" aria-hidden="true"><Face k="E15" /></span>
          <h1 className="h-xl">미리 낸 돈,<br />남은 권리까지 같이 챙겨요</h1>
          <p className="sub">이용권 · 빌려준 돈 · 받은 소식을 한곳에서 지켜볼게요.</p>
        </div>

        {me?.authenticated ? <div className="lg-actions">
          <Guard icon="check">{me.user?.name ?? "계정"}으로 이미 로그인했어요.</Guard>
          <Link className="btn pri" href="/">홈으로 가기</Link>
        </div> : <div className="lg-actions">
          <KakaoLoginButton onClick={() => start("kakao")} busy={going === "kakao"} disabled={!!going} />
          <GoogleLoginButton onClick={() => start("google")} busy={going === "google"} disabled={!!going} />
          <Link className="btn text" href="/">로그인 없이 둘러보기</Link>
          <Guard icon="shield">로그인할 때는 이름과 이메일만 받아요. 메일·캘린더는 설정에서 따로 동의할 때만 읽어요.</Guard>
          <p className="cap lg-legal">로그인하지 않으면 이 브라우저에서만 기록이 남고, 24시간이 지나면 사라져요.</p>
        </div>}
      </main>
    </div>

    <Sheet open={soon !== null} title={soon ? `${NAME[soon]} 로그인은 준비 중이에요` : ""} onClose={() => setSoon(null)}
      footer={<><Button variant="outline" onClick={() => setSoon(null)}>닫기</Button>
        <Button onClick={() => router.push("/")}>데모로 둘러보기</Button></>}>
      <p>지금은 대회 시연용 <b>데모 모드</b>예요. {soon ? NAME[soon] : ""} 계정으로 실제 로그인은 아직 연결하지 않았어요.</p>
      <p>로그인 없이도 모든 화면을 똑같이 써 볼 수 있어요. 기록은 이 브라우저에만 잠시 남아요.</p>
    </Sheet>
  </div>;
}
