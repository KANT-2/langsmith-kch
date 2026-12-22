// 없는 주소로 들어왔을 때 (ST-404)
import Link from "next/link";
import { ProductShell } from "@/components/product-shell";
import { State } from "@/components/td/flow";

export default function NotFound() {
  return <ProductShell current="/" title="떼돈">
    <State face="E14" title="화면을 찾을 수 없어요." action={<Link className="btn pri" href="/">홈으로 가기</Link>}>주소가 바뀌었거나 지워진 약속일 수 있어요.</State>
  </ProductShell>;
}
