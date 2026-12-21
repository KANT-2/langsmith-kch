// A2-1 약속 등록 방법 고르기 (v1.5). 이용권 직접 입력(POST /api/passes), 사진·문서 인식(intake → 확인 후 저장),
// 빌려준 돈 직접 입력, 공지 붙여넣기는 서버와 연결돼 있어요. 말로 등록(V1)은 아직 화면을 붙이지 않았어요.
import Link from "next/link";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Chip, Hdr } from "@/components/td/ui";

export default function Register() {
  return <ProductShell current="/passes" back="/passes" title="약속 등록">
    <Hdr face="E06" eyebrow="약속 등록" title="어떤 자료가 있어요?" sub="종류는 제가 알아서 나눌게요." sm />
    <div className="mt-16">
      <Link className="choice" href="/register/upload"><span className="em"><TdIcon name="camera" /></span><span><b>사진·문서로 이용권 등록</b><span>계약서 · 영수증 · 결제 문자 캡처 (JPG·PNG·WEBP·PDF)</span></span></Link>
      <Link className="choice" href="/register/pass"><span className="em"><TdIcon name="ticket" /></span><span><b>이용권 직접 입력</b><span>업체 · 상품 · 결제 방식</span></span></Link>
      <Link className="choice" href="/loans/new"><span className="em"><TdIcon name="edit" /></span><span><b>빌려준 돈 직접 입력</b><span>누구에게 · 얼마 · 언제까지</span></span></Link>
      <Link className="choice" href="/notices/new"><span className="em"><TdIcon name="paste" /></span><span><b>받은 공지 붙여 넣기</b><span>등록된 이용권과 대조해요</span></span></Link>
      <div className="choice" aria-disabled="true" style={{ opacity: 0.55 }}><span className="em"><TdIcon name="mic" /></span><span><b>말로 등록 <Chip tone="amber" sm>준비 중</Chip></b><span>“헬스장 3개월권 등록해 줘”</span></span></div>
    </div>
    <p className="cap mt-16">사진은 읽은 값만 초안으로 보여 드리고, 직접 확인한 뒤에 저장해요. 원본 파일은 서버에 남기지 않아요.</p>
  </ProductShell>;
}
