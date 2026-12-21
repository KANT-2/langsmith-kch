// A2-1 약속 등록 방법 고르기 (v1.5). 공지 붙여넣기·빌려준 돈 직접 입력은 서버와 연결돼 있고,
// 사진·말로 등록(자료 읽기 A2-2·A2-2b)은 문서 인식 API가 없어 미리보기로 표시해요.
import Link from "next/link";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Chip, Hdr } from "@/components/td/ui";

export default function Register() {
  return <ProductShell current="/passes" back="/passes" title="약속 등록">
    <Hdr face="E06" eyebrow="약속 등록" title="어떤 자료가 있어요?" sub="종류는 제가 알아서 나눌게요." sm />
    <div className="mt-16">
      <Link className="choice" href="/loans/new"><span className="em"><TdIcon name="edit" /></span><span><b>빌려준 돈 직접 입력</b><span>누구에게 · 얼마 · 언제까지</span></span></Link>
      <Link className="choice" href="/notices/new"><span className="em"><TdIcon name="paste" /></span><span><b>받은 공지 붙여 넣기</b><span>등록된 이용권과 대조해요</span></span></Link>
      <div className="choice" aria-disabled="true" style={{ opacity: 0.55 }}><span className="em"><TdIcon name="camera" /></span><span><b>사진 <Chip tone="amber" sm>준비 중</Chip></b><span>계약서 · 영수증 · 결제 문자 캡처</span></span></div>
      <div className="choice" aria-disabled="true" style={{ opacity: 0.55 }}><span className="em"><TdIcon name="mic" /></span><span><b>말로 등록 <Chip tone="amber" sm>준비 중</Chip></b><span>“헬스장 3개월권 등록해 줘”</span></span></div>
    </div>
    <p className="cap mt-16">이용권 자체는 아직 연습용 이용권(사용자 A)만 쓸 수 있어요. 새 이용권 등록 API가 없어요.</p>
  </ProductShell>;
}
