// 서비스 이용약관 — 로그인 없이 누구나 볼 수 있는 공개 페이지예요 (Google OAuth 프로덕션 게시용).
// 실제 코드(backend/app · frontend · voice_server)에서 확인되는 범위만 적고, 확정되지 않은 정책은 확인 필요로 표시해요.
import type { Metadata } from "next";
import Link from "next/link";
import { BackLink } from "@/components/td/back-link";
import { TdIcon } from "@/components/td/icon";

export const metadata: Metadata = {
  title: "서비스 이용약관 · 떼돈",
  description:
    "떼돈 서비스의 성격, 제공 범위, AI 판단의 한계, 승인과 모의 발송, 이용자의 권리와 의무를 정리한 이용약관입니다.",
};

const TOC = [
  ["a1", "제1조 목적"],
  ["a2", "제2조 정의"],
  ["a3", "제3조 시험 운영"],
  ["a4", "제4조 서비스 내용"],
  ["a5", "제5조 하지 않는 일"],
  ["a6", "제6조 AI 판단의 한계"],
  ["a7", "제7조 승인과 모의 발송"],
  ["a8", "제8조 계정·게스트 세션"],
  ["a9", "제9조 이용자의 의무"],
  ["a10", "제10조 지식재산권·제3자 서비스"],
  ["a11", "제11조 변경·중단"],
  ["a12", "제12조 책임의 제한"],
  ["a13", "제13조 개인정보 보호"],
  ["a14", "제14조 준거법·분쟁 해결"],
] as const;

const CONTACT_EMAIL = "zciop0115@gmail.com";

export default function TermsPage() {
  return (
    <div className="td td-app">
      <div className="td-col">
        <header className="appbar">
          <BackLink href="/login" />
          <h1>서비스 이용약관</h1>
          <span style={{ width: 44 }} />
        </header>

        <main id="main-content" tabIndex={-1} className="body legal">
          <p className="eyebrow">떼돈 · 공개 정책 문서</p>
          <h2 className="h-xl">서비스 이용약관</h2>
          <p className="sub legal-lead">
            떼돈을 쓰기 전에 알아 두어야 할 서비스 범위와 하지 않는 일을 정리했습니다.
          </p>

          <dl className="legal-meta">
            <div>
              <dt>운영자</dt>
              <dd>떼돈 팀</dd>
            </div>
            <div>
              <dt>시행일</dt>
              <dd>2026년 12월 22일</dd>
            </div>
            <div>
              <dt>문의</dt>
              <dd>
                <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
              </dd>
            </div>
          </dl>

          <p className="legal-note">
            이 약관은 떼돈이 공개한 소스 코드와 문서에서 확인되는 실제 동작을
            기준으로 작성했습니다. 구현되지 않았거나 운영 정책이 정해지지 않은 부분은 &ldquo;미구현&rdquo;·&ldquo;확인
            필요&rdquo;로 표시했으며, 운영자 이름·시행일은 확정 전 자리표시자일 수 있습니다.
          </p>

          <nav className="legal-toc mt-20" aria-label="목차">
            <strong>목차</strong>
            <ol>
              {TOC.map(([id, label]) => (
                <li key={id}>
                  <a href={`#${id}`}>{label}</a>
                </li>
              ))}
            </ol>
          </nav>

          <section id="a1" aria-labelledby="h-a1">
            <h2 id="h-a1">제1조 (목적)</h2>
            <p>
              이 약관은 <strong>떼돈 팀</strong>(이하 &ldquo;운영자&rdquo;)이 제공하는 &ldquo;떼돈&rdquo;(이하
              &ldquo;서비스&rdquo;)의 이용 조건과 절차, 이용자와 운영자의 권리·의무를 정합니다.
            </p>
          </section>

          <section id="a2" aria-labelledby="h-a2">
            <h2 id="h-a2">제2조 (정의)</h2>
            <ol>
              <li>
                <strong>&ldquo;서비스&rdquo;</strong>: 미리 낸 이용권과 빌려준 돈을 잊지 않도록 약속을 등록하고,
                받은 소식(공지)을 대조해 기한·환불·상환을 챙기며, 요청서 초안을 준비해 주는 온라인 도구.
              </li>
              <li>
                <strong>&ldquo;이용자&rdquo;</strong>: 서비스에 접속해 이용하는 사람. 로그인한 &ldquo;계정
                이용자&rdquo;와 로그인하지 않고 쓰는 &ldquo;게스트&rdquo;가 있습니다.
              </li>
              <li>
                <strong>&ldquo;이용권&rdquo;</strong>: 선결제 후 이용하는 서비스의 이용 권리.
              </li>
              <li>
                <strong>&ldquo;약속&rdquo;</strong>: 이용권·차용·상환처럼 이용자가 등록한 돈과 기한에 관한 기록.
              </li>
              <li>
                <strong>&ldquo;요청서&rdquo;</strong>: 공지·계약 내용을 근거로 서비스가 준비하는 카드사·업체·기관
                제출용 글 초안.
              </li>
              <li>
                <strong>&ldquo;모의 발송함&rdquo;</strong>: 이용자가 요청서를 승인했을 때 초안이 쌓이는 서비스 안의
                확인용 편지함. 실제로 어디에도 발송하지 않습니다.
              </li>
              <li>
                <strong>&ldquo;기억&rdquo;</strong>: 이용자가 확인한 사실 중 서비스가 다음 판단에 참고하는 항목.
              </li>
            </ol>
          </section>

          <section id="a3" aria-labelledby="h-a3">
            <h2 id="h-a3">제3조 (서비스의 성격 — 시험 운영)</h2>
            <ol>
              <li>
                서비스는 랭체인 해커톤 출품과 교육 프로젝트에서 출발한 <strong>시험 운영 단계</strong>입니다.
              </li>
              <li>
                운영자는 서비스를 무상으로 제공하며, 시험 운영 중 기능·화면·정책이 예고 없이 바뀌거나 데이터가
                초기화·중단될 수 있습니다.
              </li>
              <li>운영자는 서비스의 가용성·지속성을 보장하지 않습니다.</li>
            </ol>
          </section>

          <section id="a4" aria-labelledby="h-a4">
            <h2 id="h-a4">제4조 (서비스 내용)</h2>
            <ol>
              <li>이용권·계약서 등록(사진·PDF에서 글자 읽기 포함)</li>
              <li>공지·문자 대조와 내 약속에 미치는 영향 확인</li>
              <li>기한·청구일·환불 예정일·상환일 알림</li>
              <li>요청서 초안과 근거 자료 준비</li>
              <li>차용·상환 약속 관리</li>
              <li>말로 등록하기·음성 대화(선택)</li>
              <li>
                Google 계정 연결을 통한 Gmail·Calendar·Drive 읽기(이용자가 별도로 동의한 경우에 한함)
              </li>
              <li>확인한 기억 관리</li>
            </ol>
            <p>구체적인 화면과 기능은 시험 운영 중 달라질 수 있습니다.</p>
          </section>

          <section id="a5" aria-labelledby="h-a5">
            <h2 id="h-a5">제5조 (운영자가 하지 않는 일)</h2>
            <ol>
              <li>
                <strong>돈을 보내거나 받거나 결제하지 않습니다.</strong> 계좌·카드 연동, 송금·결제 대행 기능은
                없습니다.
              </li>
              <li>
                <strong>카드사·업체·기관·가게에 요청서를 직접 제출·발송하지 않습니다.</strong> 서비스가 만든
                초안은 이용자가 직접 확인해 내야 합니다.
              </li>
              <li>카카오톡 대화나 은행 계좌를 자동으로 읽지 않습니다.</li>
              <li>
                <strong>환불·상환·보상의 결과를 확정하거나 보장하지 않습니다.</strong>
              </li>
              <li>법률 자문이나 확정 판단을 제공하지 않습니다.</li>
            </ol>
          </section>

          <section id="a6" aria-labelledby="h-a6">
            <h2 id="h-a6">제6조 (AI 판단의 한계)</h2>
            <ol>
              <li>
                서비스의 분류·요약·요청서 초안은 규칙과 AI 모델(OpenAI API 등)을 함께 이용하며, AI 모델이 설정되지
                않은 경우 규칙 기반으로만 동작합니다.
              </li>
              <li>
                AI 판단은 틀릴 수 있습니다. 출처·근거가 원문과 맞지 않으면 요청서를 만들지 않거나 &ldquo;확인
                필요&rdquo;·&ldquo;보류&rdquo;로 표시합니다.
              </li>
              <li>
                이용자는 AI 판단을 참고 자료로만 쓰고, 제출 전 원문과 근거를 직접 확인해야 합니다.
              </li>
            </ol>
          </section>

          <section id="a7" aria-labelledby="h-a7">
            <h2 id="h-a7">제7조 (이용자의 승인과 모의 발송)</h2>
            <ol>
              <li>
                요청서는 이용자가 내용을 확인하고 &ldquo;승인&rdquo;을 눌러야만 모의 발송함에 기록됩니다.
              </li>
              <li>
                승인은 24시간 안에 하며, 근거 인용이 원문 대조를 통과한 요청서만 승인할 수 있습니다(운영 설정).
              </li>
              <li>모의 발송은 서비스 안의 기록일 뿐이며 실제 외부 발송·제출이 아닙니다.</li>
              <li>승인 전에는 요청서를 저장·발송하지 않습니다.</li>
            </ol>
          </section>

          <section id="a8" aria-labelledby="h-a8">
            <h2 id="h-a8">제8조 (계정·게스트 세션)</h2>
            <ol>
              <li>로그인은 Google 또는 카카오 OAuth로 합니다. 운영자는 비밀번호를 저장하지 않습니다.</li>
              <li>로그인하지 않은 게스트 기록은 마지막 사용 후 24시간이 지나면 서버에서 자동 삭제됩니다.</li>
              <li>로그인한 계정의 데이터는 계정에 유지되며, 로그아웃해도 남습니다.</li>
              <li>
                이용자는 설정에서 &ldquo;내 데이터 모두 지우기&rdquo;로 세션 데이터를 지울 수 있고, 로그인한
                계정은 설정 &gt; 계정 &gt; &ldquo;계정 삭제&rdquo;로 계정과 연결된 모든 데이터(계정 정보·로그인
                연결·이용 기록)를 서버에서 삭제할 수 있습니다. 삭제한 뒤에는 되돌릴 수 없습니다.
              </li>
              <li>
                Google·카카오 계정과의 연결, 제3자 서비스 이용에는 해당 서비스의 약관이 함께 적용됩니다.
              </li>
            </ol>
          </section>

          <section id="a9" aria-labelledby="h-a9">
            <h2 id="h-a9">제9조 (이용자의 의무)</h2>
            <ol>
              <li>본인 소유이거나 정당한 권한이 있는 자료만 올려야 합니다.</li>
              <li>타인의 주민등록번호·연락처 등 개인정보를 함부로 올려서는 안 됩니다.</li>
              <li>
                서비스를 법령·공공질서에 어긋나는 목적으로 이용하거나, 다른 사람의 계정·세션을 부정하게
                이용해서는 안 됩니다.
              </li>
              <li>입력한 정보(금액·날짜·계약 내용)의 정확성을 확인할 책임은 이용자에게 있습니다.</li>
            </ol>
          </section>

          <section id="a10" aria-labelledby="h-a10">
            <h2 id="h-a10">제10조 (지식재산권과 제3자 서비스)</h2>
            <ol>
              <li>
                서비스 화면·글·디자인의 권리는 운영자에게 있습니다. 이용자가 입력한 자료의 권리는 이용자에게
                있습니다.
              </li>
              <li>
                OpenAI, Google, LangSmith, Vercel, AWS 등 제3자 서비스 이용에는 각 사업자의 약관·정책이
                적용됩니다.
              </li>
            </ol>
          </section>

          <section id="a11" aria-labelledby="h-a11">
            <h2 id="h-a11">제11조 (서비스의 변경·중단)</h2>
            <ol>
              <li>운영자는 시험 운영 중 서비스의 전부 또는 일부를 변경·중단·종료할 수 있습니다.</li>
              <li>
                중단·종료 시 데이터가 삭제될 수 있으며, 운영자는 사전 고지에 합리적인 노력을 다합니다(개별 고지
                의무·기간은 <strong>확인 필요</strong>).
              </li>
            </ol>
          </section>

          <section id="a12" aria-labelledby="h-a12">
            <h2 id="h-a12">제12조 (책임의 제한)</h2>
            <ol>
              <li>
                서비스는 무상으로 시험 제공되며, 운영자는 서비스 이용으로 인한 결과(환불·상환 실패, 기한 누락,
                요청서 내용 등)를 보장하지 않습니다.
              </li>
              <li>
                운영자는 고의 또는 중대한 과실이 없는 한 서비스 중단·데이터 손실·제3자 서비스 장애로 인한 손해를
                책임지지 않습니다.
              </li>
              <li>이 조는 관련 법령상 운영자의 책임을 배제할 수 없는 부분에는 적용되지 않습니다.</li>
            </ol>
          </section>

          <section id="a13" aria-labelledby="h-a13">
            <h2 id="h-a13">제13조 (개인정보 보호)</h2>
            <p>
              개인정보 처리에 관한 사항은 <Link href="/privacy">개인정보처리방침</Link>에 따릅니다.
            </p>
          </section>

          <section id="a14" aria-labelledby="h-a14">
            <h2 id="h-a14">제14조 (준거법 및 분쟁 해결)</h2>
            <ol>
              <li>이 약관은 대한민국 법률을 따릅니다.</li>
              <li>
                분쟁은 운영자와 이용자의 성실한 협의로 해결하며, 협의가 되지 않으면 대한민국 법원에 제소합니다
                (관할 법원 등 세부 사항은 <strong>확인 필요</strong>).
              </li>
            </ol>
          </section>

          <section id="addenda" aria-labelledby="h-addenda">
            <h2 id="h-addenda">부칙</h2>
            <ol>
              <li>이 약관은 2026년 12월 22일부터 시행합니다.</li>
              <li>
                운영자: 떼돈 팀 · 문의: <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
              </li>
            </ol>
          </section>

          <nav className="legal-links" aria-label="관련 문서">
            <Link className="link" href="/privacy">
              개인정보처리방침 보기 <TdIcon name="right" />
            </Link>
            <Link className="link" href="/login">
              로그인 화면으로 <TdIcon name="right" />
            </Link>
          </nav>
          <p className="legal-foot">
            떼돈 팀 · 이 문서는 공개 코드 기준으로 작성된 초안이며, 운영자명·시행일은 확정 전
            자리표시자일 수 있습니다.
          </p>
        </main>
      </div>
    </div>
  );
}
