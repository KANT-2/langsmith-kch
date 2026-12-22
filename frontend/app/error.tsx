// 화면을 그리다가 멈췄을 때 (ST-500). 어떤 오류인지 추측해서 말하지 않아요.
"use client";
import Link from "next/link";
import { ProductShell } from "@/components/product-shell";
import { State } from "@/components/td/flow";

export default function ErrorPage({ retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return <ProductShell current="/" title="떼돈">
    <State face="E14" alert title="화면을 여는 데 문제가 생겼어요." action={<div className="btn-row"><button type="button" className="btn pri" onClick={() => retry()}>다시 열기</button><Link className="btn text" href="/">홈으로 가기</Link></div>}>저장된 기록은 그대로예요.</State>
  </ProductShell>;
}
