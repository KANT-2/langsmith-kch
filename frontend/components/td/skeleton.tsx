// 화면이 넘어가는 동안 보이는 틀. 진짜 화면과 같은 배경·앱바에 내용 자리만 회색 상자로 채워요.
// loading.tsx에서는 ProductShell 대신 LoadingFrame을 써요. ProductShell은 지나온 화면과 보던 높이를 기록해서(useTrail),
// 대기 화면에서 한 번 더 돌면 뒤로 왔을 때 보던 자리로 돌아가지 못해요.
import type { ReactNode } from "react";
import { BackLink } from "./back-link";

/** 뒤로 가기가 있는 하위 화면의 틀. title·back은 진짜 화면이 처음 보여 주는 값과 같게 넣어요. */
export function LoadingFrame({ title, back, cta, children }: { title: string; back?: string; cta?: ReactNode; children: ReactNode }) {
  return <div className="td td-app"><div className="td-col">
    <header className="appbar">{back ? <BackLink href={back} /> : <span style={{ width: 44 }} />}<h1>{title}</h1><span style={{ width: 44 }} /></header>
    <main id="main-content" tabIndex={-1} className={`body ${cta ? "has-cta" : ""}`}>{children}</main>
    {cta && <div className="ctabar">{cta}</div>}
  </div></div>;
}

const Box = ({ w, h }: { w: number | string; h: number }) => <span className="sk-box" style={{ width: w, height: h }} />;

/** 이용권 상세의 항목 여섯 줄: [이름 너비, 아래 작은 글씨 너비(없으면 0)] */
const ROWS = [[72, 0], [96, 136], [80, 168], [48, 80], [88, 200], [72, 0]];
/** 이용권 상세: 상태 → 남은 횟수 → 막대 → 항목 여섯 줄. 글자는 화면을 읽어 주는 도구에만 들려요. */
export function PassSkeleton() {
  return <div role="status"><span className="sr">이용권을 불러오고 있어요.</span>
    <div className="sk" aria-hidden="true">
      <div className="sk-lead"><Box w={64} h={26} /><Box w={148} h={32} /><Box w="56%" h={18} /></div>
      <Box w="100%" h={8} /><div className="sk-row"><Box w={64} h={14} /><Box w={88} h={14} /></div>
      <div className="mt-24">{ROWS.map(([w, sub], i) => <div className="sk-row line" key={i}><Box w={w} h={16} /><div className="sk-end"><Box w={104} h={16} />{sub > 0 && <Box w={sub} h={12} />}</div></div>)}</div>
    </div></div>;
}

/** 아래 고정 버튼 자리 */
export function CtaSkeleton() {
  return <span className="sk-box" style={{ width: "100%", height: 52 }} aria-hidden="true" />;
}
