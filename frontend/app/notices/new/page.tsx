// 받은 소식 전달하기 (v1.5 N1 → 공지 붙여넣기). 기존 NoticeForm(POST /api/notices)을 그대로 써요.
import { NoticeForm } from "@/components/notice-form";
import { ProductShell } from "@/components/product-shell";
import { Hdr } from "@/components/td/ui";

export default async function NewNotice({ searchParams }: { searchParams: Promise<{ pass?: string }> }) {
  const { pass } = await searchParams;
  return <ProductShell current="/notices" back="/notices" title="소식 전달하기">
    <Hdr face="E12" eyebrow="받은 소식" title={<>센터에서 받은 공지를<br />그대로 붙여 넣어 주세요</>} sub="공지 원문은 판단을 위한 자료로만 확인해요." sm />
    <div className="sj"><NoticeForm passId={pass} /></div>
  </ProductShell>;
}
