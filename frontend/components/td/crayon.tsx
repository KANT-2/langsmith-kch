// 크레용 낙서. 떼돈이 직접 그어 둔 표시예요. 돈·법률 문장에는 쓰지 않고 날짜, 큰 숫자, 메뉴 표시에만 써요.
// 색: 오늘 = 빨강, 강조 밑줄 = 라임·코랄(기존 브랜드 색). 모두 장식이라 읽어 주기에서는 빠져요.

/** 크레용 결 필터. 앱 틀에 한 번만 넣어요. */
export function CrayonDefs() {
  return <svg className="crayon-defs" width="0" height="0" aria-hidden="true"><defs>
    <filter id="crayon" x="-15%" y="-15%" width="130%" height="130%">
      <feTurbulence type="fractalNoise" baseFrequency="0.55" numOctaves="2" seed="4" result="grain" />
      <feDisplacementMap in="SourceGraphic" in2="grain" scale="2.6" result="rough" />
      <feColorMatrix in="grain" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -7 5.3" result="gaps" />
      <feComposite in="rough" in2="gaps" operator="in" />
    </filter>
    <filter id="crayon-soft" x="-10%" y="-10%" width="120%" height="120%">
      <feTurbulence type="fractalNoise" baseFrequency="0.25" numOctaves="2" seed="7" result="grain" />
      <feDisplacementMap in="SourceGraphic" in2="grain" scale="1.8" />
    </filter>
  </defs></svg>;
}
/** 오늘 날짜: 두 번 돌려 그린 빨간 크레용 동그라미와 별 */
export function CrayonCircle() {
  return <svg className="crayon circle" viewBox="0 0 48 44" aria-hidden="true"><g filter="url(#crayon)">
    <path pathLength="1" d="M36 3.5C23 .5 7 6 4.5 18c-2.5 12.5 8.5 22 21 21.5 12-.5 19.5-9 18-20C42 8.5 30 3 14.5 8.5" />
    <path pathLength="1" d="M17 5.5C8 9.5 4.5 19 8 28.5c3.5 8.5 14 11 23 8 9.5-3.5 13-12.5 9.5-21.5" />
    <path className="star" pathLength="1" d="M41.5 -3.5l2.2 5.2 5.6.3-4.3 3.7 1.5 5.5-5-3-4.8 3.2 1.3-5.7-4.5-3.5 5.7-.6z" /></g></svg>;
}
/** 강조 밑줄: 삐뚤빼뚤 한 줄 */
export function CrayonLine({ tone = "lime" }: { tone?: "lime" | "red" }) {
  return <svg className={`crayon line ${tone}`} viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><path filter="url(#crayon)" d="M2 6.5C18 3 33 7.5 49 5s31-3 49 .5M6 8.5c24-2.5 50-1 78-2" /></svg>;
}
