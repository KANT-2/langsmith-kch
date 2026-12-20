# 떼돈 | 폐업 문자에서 승인까지

2026.12.18  /  팀 내부 전략 보고서

## 1. 핵심 요약

**바꾸기 1**  첫 15초에 폐업 문자와 다음 카드 청구를 함께 보여 주세요. 공지를 읽고 요청서를 준비하기까지 사용자가 덜어낸 일을 보여 줍니다. D-01, D-02, R-02

**바꾸기 2**  HOLD 화면에는 결정을 바꿀 질문 하나와 지금까지 확인된 사실을 남겨요. 승인 잠금 이유와 모의 발송 0건이 함께 보여야 합니다. H-06, C-04, G1

**바꾸기 3**  판단 53건과 상태 등 40건을 나눠 보고하고 필수 안전 38건은 따로 확대해 보여 주세요. 정답셋 규모는 실행 성적과 구별합니다. G1, F-02

**유지 1**  192만 원은 미이용분 단순 환산, 160만 원은 남은 할부 원금입니다. 둘을 더하거나 환급액으로 약속하지 않습니다. G1, R-11

**유지 2**  금액과 경로는 코드로 정합니다. 요청서 AI는 검증한 원문에 연결된 문장만 쓰고, 근거가 없으면 승인을 막습니다. G2, L-01, F-06

**유지 3**  사용자 승인, 정정 시 이전 승인 무효화, 중복 처리 방지와 세션 분리를 지킵니다. 외부 전송은 없고 모의 발송함만 씁니다. G1, H-09

## 2. 사례 표

자료 본문 확인 65건과 부분 확인 5건을 분리했습니다. 연도가 없는 항목은 조사 시점의 공개 자료로, 발표 연도를 찾지 못했습니다. — 는 찾지 못함 또는 해당 자료에 공개되지 않음입니다.

① 초반 가치   ② 보류 경험   ③ 규칙과 AI   ④ 평가   ⑤ 신뢰와 브랜드

수상은 부문별 기록입니다. 기술은 팀 또는 제공자 설명에 한정합니다. L은 관련 계약 검토까지 포함하며 검색 구조가 공개되지 않은 제품을 RAG로 단정하지 않습니다.

각 행의 날짜와 수치는 같은 ID의 출처에 근거합니다. 출처 목록의 URL은 클릭할 수 있습니다. 팀 일정과 예시는 제공 자료, 콘티와 인시는 제안입니다.

### H  사람이 승인하는 해커톤 수상작  (15)

| ID | 이름 / 주체 / 연도 | 문제와 사용자 | 트리거 | 근거 | 사람 개입 | 불확실성 | 안전장치 또는 절차 | 기술 | 결과 | 우리 적용 제안 | 출처 | 검증 | 0~30초 / 30~90초 / 이후 | 확인 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| H-01 | RELAY / Slack Agent Builder Challenge 2026 | 담당자가 고객 질문을 놓침 | Slack 문의 | 채널 맥락과 인용 | 초안을 검토하고 게시 승인 | 문제 표시 | 승인 후에만 게시, 해결 기록 | Slack | New Slack Agent 2위 | ①② 초안 옆 원문, 승인 후 처리 기록 | [1](https://devpost.com/software/relay-gjvtm8) · [2](https://www.youtube.com/watch?v=vvf3aMxv6k8) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-02 | Lumen / hack.msa 2026 | 비영리단체의 제한 기금 오용 | 카드 결제 | 가맹점, 분류, 지출 규칙 | 담당자 승인함 | 허용, 거부, 검토 분기 | 결제 시 규칙 적용 | Stripe, Next.js | 메인 2위 | ③ 거부와 정보 부족 구별 | [1](https://devpost.com/software/lumen-pafk2e) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-03 | Countersign / &HACKS XII 2026 | 사업주의 위장 청구 피해 | 결제 요청 | 거래처 이력과 청구 정보 | 휴대폰 승인 | 이상 결제 표시 | 차단 근거를 대시보드에 표시 | Claude, Solana 개발망 | Bronze 및 MLH Solana 부문 | ①③ 변경 전후 비교, 자동결제는 제외 | [1](https://devpost.com/software/countersign-fre3xy) · [2](https://www.youtube.com/watch?v=-eReez7Atvw) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-04 | Lawgorithm / Knight Hacks VIII 2025 | 법률 실무자의 반복 회신 | 의뢰인 메시지 | 메시지, 사건 자료 | 변호사가 편집 후 승인 | 검토함에 대기 | 발송 전 검수 단계 | FastAPI, Whisper | AMD 및 Morgan & Morgan 부문 | ②⑤ 문장 수정 뒤 다시 승인 | [1](https://devpost.com/software/lawgorithm-815k2x) · [2](https://www.youtube.com/watch?v=toI8_0oCX8Y) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-05 | LOCATR / DeerHacks V 2026 | 모임 장소 탐색과 공유 | 모임 계획 요청 | 비용, 장소 맥락, 현지 위험 | 공유 전 사용자 허가 | 승인 대기 | 허가 후 Gmail 권한 사용 | LangGraph, Auth0 | Auth0 부문 | ① 추천과 전송 권한을 분리 | [1](https://devpost.com/software/pathfinder-6h8y1v) · [2](https://www.youtube.com/watch?v=ad4RxTxqyXM) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-06 | TRIPWIRE / HackTrent 2026 | 관리자가 위험 작업 통제 | 에이전트 도구 호출 | 작업별 위험 정책 | 추가 인증 후 승인 | 위험 이유 표시 후 중지 | 거부 시 실행 금지 | Gemini, Auth0 MFA | MLH Auth0 부문 | ② 승인 잠금 이유를 버튼 옆에 | [1](https://devpost.com/software/tripwire-1u28yl) · [2](https://www.youtube.com/watch?v=9S_XcACxu34) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-07 | Sentinel / REAL Agent Challenge 2025 | 관리자가 정책 위반을 놓침 | 위험한 에이전트 행동 | 정책 검사와 판단 이유 | 관리자에게 음성 확인 | 정책 실패를 사람에게 전달 | 위험 근거 표시 | Telnyx, Sentry | Sentry 및 Telnyx 부문 | ②③ 긴 설명 대신 결정 질문 하나 | [1](https://devpost.com/software/sentinel-23oidp) · [2](https://www.youtube.com/watch?v=cKmwmj3Fqbk) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-08 | Department of Incidents / Auth0 2026 | 장애 복구 시 권한 혼선 | 장애 대응 중 PR 제안 | 활동 내역, 코드 소유자 | 당직자 피드백과 소유자 검토 | 응답 지연 시 별도 정책 | 승인자별 권한 분리 | Auth0, Slack | 대상 | ④ 피드백, 거절, 최종 승인 구분 | [1](https://devpost.com/software/department-of-incidents) · [2](https://www.youtube.com/watch?v=HSvFtLOIz9E) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-09 | Checkpoint / HackRice 16 2026 | AI 산출물의 자기 승인 | 작업물 제출 | 작업자, 검토 회차, 시각 | 권한자가 독립 승인 | 검토 대기 | 자기 승인 차단과 이력 | Gemini, Vultr | MLH Vultr 부문 | ④ 요청서 버전과 승인자 연결 | [1](https://devpost.com/software/checkpoint-tey0sk) · [2](https://www.youtube.com/watch?v=2PuFyjAs7JA) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-10 | Wingman / Autonomous Agents 2026 | 창업자의 행사 인맥 탐색 | 참가자 조사 | 조사 결과와 편집 이력 | 소개 문구 수정, 수락, 거절 | 자료 충분성 평가 | 연락 전 승인 | Neo4j, Tavily | Tavily 및 Yutori 부문 | ①⑤ 선호 변경 시 문구 대조 | [1](https://devpost.com/software/wingman-fca73y) · [2](https://vimeo.com/1169020781) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-11 | SRE:agent / Startup Week 2026 | 운영자 수동 장애 대응 | 장애 경보 | 운영 지침, 장애 정보 | Slack 버튼으로 승인 | 승인 요청 | 실행 기록 | Slack, Databricks | AI Automation 부문 | ④ 승인과 실행 결과 별도 기록 | [1](https://devpost.com/software/sre-agent-diolvu) · [2](https://www.youtube.com/watch?v=Ce_o5DoO52E) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-12 | Vigil / Production Agents 2025 | 운영팀 야간 장애 판단 | PagerDuty 경보 | 로그와 위험 수준 | 위험 건 Slack 승인 | 낮은 확신도 이관 | 실행 뒤 검증 단계 | Claude, Lightpanda | Lightpanda 및 Skyflow 부문 | ③④ 모의 발송함 재조회 | [1](https://devpost.com/software/productionagents) · [2](https://www.youtube.com/watch?v=2eXOfQJhvXQ) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-13 | Aegis Wallet / MIT Bitcoin 2026 | 지갑 사용자의 한도 초과 | 결제 요청 | 지급 한도, 잔여 예산 | 임계 초과 시 생체 승인 | 예산 소진 시 보충 요청 | 지갑 계층에서 거부 | Claude, LND | 커뮤니티상 | ③ 금액 제한은 서버에서 강제 | [1](https://devpost.com/software/aegis-wallet) · [2](https://github.com/PraneethGunas/aegis-wallet) · [3](https://www.youtube.com/watch?v=d1pWHBiX3Hg) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-14 | FlightGuard / Airia AI Agents 2026 | 운영자의 위험 검토 누락 | 계획 요청 | 기상과 공역 자료 | 검토 후 명시적 허가 | 승인 전 대기 | 최종 문서 생성 분리 | Airia MCP | Active Agents 2위 | ②④ 승인 대기 상태를 API로 확인 | [1](https://devpost.com/software/flightguard-ai-mission-planner) · [2](https://github.com/comsompom/flight_guard_ai_aria_agent/tree/26143cbbc15539e0c32a4eab3eb38cd57bf73b65) · [3](https://www.youtube.com/watch?v=59oJICVYeNY) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |
| H-15 | Aftershock / HopHacks Fall 2026 | 구조팀이 산재한 정보를 종합 | 새 재난 정보 | 현장 상황과 현재 목표 | 목표 변경 시 승인 | 목적이 바뀌면 정지 | 기존 임무 변경 제한 | OpenAI | Bloomberg 공익 부문 | ② 정정 공지로 이전 결정을 멈춤 | [1](https://devpost.com/software/aftershock-wd7a4s) · [2](https://www.youtube.com/watch?v=V7qytXMbNnU) | 확인 | 미확인 / 미확인 / 미확인 | Devpost 수상란과 팀 설명 |

### C  청구와 소비자 권리  (13)

| ID | 이름 / 주체 / 연도 | 문제와 사용자 | 트리거 | 근거 | 사람 개입 | 불확실성 | 안전장치 또는 절차 | 기술 | 결과 | 우리 적용 제안 | 출처 | 검증 | 0~30초 / 30~90초 / 이후 | 확인 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C-01 | Recoup Get Your Money Back / 개발팀 2026 | 소비자의 항의 편지 작성 부담 | 상황 선택 | 업체, 금액, 날짜 | 사실 확인과 수정 후 직접 전송 | 안내 질문 | 발송 여부를 사용자가 기록 | Android 데모 | 성과 미확인 | ① 요청서와 후속 확인일 묶기 | [1](https://devpost.com/software/recoup-get-your-money-back) | 확인 | 해당 없음 | 팀 시연 설명 |
| C-02 | Revolut / 카드 이의제기 | 카드 사용자의 거래 분쟁 | 내역 선택 | 가맹점 답변과 거래 증빙 | 이의 양식 제출 | 증빙 보강 | 거래 단위 접수 | — | — | ② 가맹점 답변 첨부 유도 | [1](https://help.revolut.com/en-US/help/card-payments-withdrawals/refunds/dispute-a-card-transaction/) | 확인 | 해당 없음 | 제공자 문서 |
| C-03 | PayPal / Resolution Center | 구매자와 판매자 분쟁 | 거래 이의 | 분쟁 대화와 거래 내역 | 당사자 간 협의 | 결렬 시 청구로 이관 | 미전환 시 자동 종료 기한 | — | — | ① 이의와 정식 청구 단계 구분 | [1](https://www.paypal.com/us/webapps/mpp/security/disputes-chargebacks) | 확인 | 해당 없음 | 제공자 문서 |
| C-04 | Rocket Money / 해지 도우미 2026 | 회원의 구독 해지 수고 | 반복 결제 선택 | 구독별 양식 | 대행 요청 | 부족 정보 이메일 질문 | 해지 확인 뒤 상태 안내 | — | — | ② 요청 중과 완료 구별 | [1](https://help.rocketmoney.com/en/articles/934402-how-do-i-cancel-a-subscription-on-rocket-money) | 확인 | 해당 없음 | 제공자 문서 |
| C-05 | Resolver UK / 민원 관리 | 소비자가 민원 이력을 잃음 | 업체 민원 제기 | 사건별 문서 | 사용자가 사건 관리 | — | 개별 사건 파일 | — | — | ① 처리 기록에서 근거 재열람 | [1](https://www.resolver.co.uk/about) | 부분 확인 | 해당 없음 | 기관 검색 발췌 |
| C-06 | 삼쩜삼 / 환급 재검토 | 신고자의 예상액 변동 | 제출 정보 재검토 | 신고 자료 | 감액 알림 후 기한 내 취소 가능 | 감액 조건 충족 시 통지 | 취소하지 않으면 자동 신고 안내 | — | — | ⑤ 변경 이유와 새 금액 병기 | [1](https://help.3o3.co.kr/hc/ko/articles/4410625801497-%ED%99%98%EA%B8%89-%EC%98%88%EC%83%81-%ED%99%98%EA%B8%89%EC%95%A1%EC%9D%B4-%EB%B3%80%EB%8F%99%EB%90%98%EC%97%88%EC%96%B4%EC%9A%94) | 확인 | 해당 없음 | 제공자 문서 |
| C-07 | 토스 / 숨은 환급액 찾기 | 신고자의 실제 입금액 혼동 | 입금액 차이 | 연도별 신고와 입금 내역 | 두 세목 입금 확인 | 국세와 지방세 시차 안내 | 항목별 대조 | — | — | ⑤ 서로 다른 금액의 의미 표시 | [1](https://support.toss.im/faq/5826) | 부분 확인 | 해당 없음 | 기관 검색 발췌 |
| C-08 | 서민금융진흥원 / 휴면예금찾아줌 | 원권리자가 예금을 못 찾음 | 조회와 지급 신청 | 본인 명의 예금 | 본인 확인 | 창구 절차 안내 | 권리자 확인 | — | — | ① 조회와 지급 신청 분리 | [1](https://www.kinfa.or.kr/cyber/appInfo/sleepMoneyInf.do) | 부분 확인 | 해당 없음 | 기관 검색 발췌 |
| C-09 | 내보험찾아줌 / 생명보험협회 | 미청구 보험금을 놓침 | 본인 조회 | 계약과 미지급 내역 | 인증 후 확인 | — | 계약자와 수익자 구분 | — | — | ③ 수신 자격부터 확인 | [1](https://cont.insure.or.kr/cont_web/information/information.do) | 확인 | 해당 없음 | 제공자 문서 |
| C-10 | AirHelp / 항공 청구 안내 2026 | 승객의 지연 보상 판단 | 운항 차질 | 항공편과 예약 자료 | 청구 양식 작성 | 적격성 확인 | 비용과 절차 안내 | — | — | ① 이용권 정보부터 채우기 | [1](https://www.airhelp.com/en/blog/how-to-use-airhelp-to-claim-flight-compensation/) | 확인 | 해당 없음 | 제공자 문서 |
| C-11 | Flightright / 대체 여정 비용 | 승객의 대체편 비용 구별 | 결항과 재예약 | 원예약, 대체편 청구서 | 서류 제출 | 필수 문서 안내 | 다른 비용 항목 구분 | — | — | ② 경로별 첨부 자료를 분리 | [1](https://www.flightright.com/your-rights/ticket-refund-travel-reimbursement) | 확인 | 해당 없음 | 제공자 문서 |
| C-12 | Refundable.me / Tiketti 조건 | 예약자가 참석 불가 | 예약 취소 사유 | 사유별 증빙 | 환불 신청 | 증명 가능 여부 확인 | 적용 조건과 제외 사유 | — | — | ② 낼 수 있는 증빙만 질문 | [1](https://www.refundable.me/tiketti/en) | 확인 | 해당 없음 | 제공자 문서 |
| C-13 | Skycop / 항공 보상 안내 2025 | 승객의 증빙 미비 | 청구 양식 작성 | 여행 증빙 | 나중에 첨부 가능 | 누락 문서 이메일 알림 | 미비 시 승인 지연 안내 | — | — | ② 필요한 한 장만 다시 요청 | [1](https://www.skycop.com/news/passenger-rights/how-to-flight-compensation-claim/) | 확인 | 해당 없음 | 제공자 문서 |

### R  선불 피해와 실제 대응  (15)

| ID | 이름 / 주체 / 연도 | 문제와 사용자 | 트리거 | 근거 | 사람 개입 | 불확실성 | 안전장치 또는 절차 | 기술 | 결과 | 우리 적용 제안 | 출처 | 검증 | 0~30초 / 30~90초 / 이후 | 확인 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R-01 | 필라테스 개시 전 폐업 / 한국소비자원 2025 사례1 | 결제 후 수업을 못 받은 회원 | 영업 종료 문자 | 계약, 결제, 개시일 | 연락과 증빙 확보 | 연락 두절 | 잔여 횟수 자료 보존 권고 | — | 개별 환급 미확인 | ② 개시 전 이용 여부를 먼저 질문 | [1](https://www.kca.go.kr/kca/sub.do?menukey=5293&mode=view&no=1003858869) · [2](https://www.kca.go.kr/webzine/board/view?div=kca_2505&linkId=839&menuId=MENU00307) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-02 | 헬스장 폐업 공고 / 한국소비자원 2009 사례6 | 이용 중 서비스 중단 | 출입문 공지 | 연간 계약과 할부 내역 | 소비자가 카드사에 통지 검토 | 연락 두절 | 잔여 할부 구분 | — | 실제 수용 미확인 | ① 사진도 입력 경로로 제안 | [1](https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1000939225) · [2](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1020469077) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-03 | 스포츠센터 중단 / 한국소비자원 2007 사례6 | 폐업 뒤 월 인출 지속 | 반복 청구 | 카드 명세와 종료일 | 회원의 항변 검토 | 지급 중단 여부 확인 필요 | 할부 안내 | — | 추가 인출 보고, 회수 미확인 | ③ 남은 할부 유무 검사 | [1](https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1000651490) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-04 | 발관리 지점 폐업 / 한국소비자원 2012 | 본사와 계약 상대 혼동 | 지점 운영 종료 | 지점 계약과 사업자 | 본사에 환급 요청 | 독립 사업자 이견 | 계약 상대 대조 권고 | — | 본사 거절 | ② 지점 일치 전 보류 | [1](https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1001205943&page=19) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-05 | 머지포인트 / 소비자분쟁조정위원회 2022 | 선불 포인트 관련 집단 분쟁 | 사용 제한 사태 | 집단분쟁 사건 기록 | 위원회 조정 | 수락과 이행 확인 필요 | 조정 절차 | — | 조정결정 공표, 입금 미확인 | ⑤ 결정과 수령 분리 | [1](https://www.kca.go.kr/home/sub.do?menukey=4002&mode=view&no=1003333425) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-06 | 티몬과 위메프 / 정부, 한국소비자원 2024~25 | 구매자의 미이용 상품 대금 | 정산 지연 | 결제 수단, 상품 종류, 기존 환불 | 카드사, PG 또는 분쟁 절차 | 일부 불성립 시 소송지원 신청 | PG 전액 환급자는 지원 제외 | — | 8월 21일 일반상품과 상품권 총 359억 원 환불 발표, 여행 등 일부 불성립 | ③ 해결 건 재신청 방지 | [1](https://www.korea.kr/news/policyNewsView.do?newsId=148932349) · [2](https://www.kca.go.kr/kca/sub.do?menukey=5083&mode=view&no=1003818856&page=2) · [3](https://www.korea.kr/news/policyNewsView.do?newsId=148932878) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-07 | 제이월드투어 / 한국소비자보호원 2005 | 완납한 여행객의 예약 불이행 | 출발 직전 취소 문자 | 이체와 예약, 가입 기록 | 등록과 보증 확인 | 보험 미가입 | 업체별 가입 구분 | — | 해당 보증 경로 불가 | ② 보증 존재를 추정하지 않기 | [1](https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1000473771) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-08 | Thomas Cook / 영국 CAA 2020 발표 | 도산으로 예약을 잃은 여행객 | 영업 중단 | ATOL 보호 예약과 청구 | 여행객 신청 | 불완전 자료 등 지연 | 보호제도 심사 | — | 발표 당시 접수분 99% 초과 처리, 대부분 지급 | ⑤ 분모와 기준일 병기 | [1](https://corpwebv6-stg.caa.co.uk/newsroom/news/99-of-thomas-cook-claims-now-settled/) | 부분 확인 | 해당 없음 | CAA 보조 도메인 본문 |
| R-09 | NetSpend / 미국 FTC 2018 | 선불카드 예치금 접근 불가 | 사용 제한 | 대상자별 미접근 자금 | FTC 환급 절차 | — | 합의에 따른 반환 | — | 1천만 달러 초과 수표 발송 | ① 발송과 수령 분리 | [1](https://www.ftc.gov/news-events/news/press-releases/2018/09/ftc-returns-more-10-million-netspend-customers) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-10 | ABCmouse / 미국 FTC 2021 | 교육 구독자 자동 청구 피해 | 가입 연장과 해지 곤란 | 구독과 청구 자료 | FTC 환급 집행 | — | 합의 명령 | — | 970만 달러 초과 환급 발송 | ⑤ 취소 버튼과 결과 명시 | [1](https://www.ftc.gov/news-events/news/press-releases/2021/04/ftc-sends-refunds-consumers-unfairly-billed-abcmouse-memberships) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-11 | 피트니스 해지 / 소비자분쟁조정위 2010~11 | 카드사와 센터의 부담 중복 혼동 | 해지와 항변 | 해지일, 청구 회차 | 카드사 이견 후 조정 | 이용 가능성 다툼 | 중복 합산 방지 | — | 센터 54만9천 원 중 48만 원 연대 지급 결정 | ⑤ 두 금액을 더하면 안 되는 이유 | [1](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1001077969) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-12 | 학원 폐업 / 소비자분쟁조정위 2003 | 미수강 기간 수강료 | 폐업 안내문 | 수강일과 카드 내역 | 항변과 조정 | 부분 이행 기간 산정 | 미수강분 분리 | — | 62만5천 원 환급 결정 | ③ 휴회와 이용일 검증 | [1](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&seq=1000317264) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-13 | 휴대전화 충전 약정 / 소비자분쟁조정위 2007 | 선충전 약정 불이행 | 미충전과 폐업 | 통지일, 결제 내역 | 카드사 통지 | 통지 뒤 인출분 확인 | 이미 낸 돈과 이후 청구 분리 | — | 일부 반환과 잔액 청구권 부존재 결정 | ① 다음 결제일과 통지일 구분 | [1](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1000671690) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-14 | 투자 자문 강의 / 소비자분쟁조정위 2009 기한 | 일부 미이행 시 책임 구분 | 강의 미실시 | 기존 자문 제공 내역 | 업체와 카드사 각각 조정 | 상당 부분 이행 인정 | 경로별 결론 분리 | — | 업체 지급 결정, 카드사 상대 조정 안 함 | ③ 한 경로의 실패를 다른 경로로 전파 금지 | [1](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1000843784) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| R-15 | 콘도회원권 / 소비자분쟁조정위 2009~10 | 판매사 폐업과 지원 약정 미이행 | 할부 지원 중단 | 회원 계약과 출금 내역 | 카드사 이견 후 조정 | 보증금 성격 다툼 | 통지 뒤 출금분 분리 | — | 일부 환급 및 잔여 청구권 부존재 결정 | ③ 계약 성격이 모호하면 검토 | [1](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1000991326) | 확인 | 해당 없음 | 기관 결정문 |

### L  법률 검색과 계약 검토  (8)

| ID | 이름 / 주체 / 연도 | 문제와 사용자 | 트리거 | 근거 | 사람 개입 | 불확실성 | 안전장치 또는 절차 | 기술 | 결과 | 우리 적용 제안 | 출처 | 검증 | 0~30초 / 30~90초 / 이후 | 확인 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| L-01 | 슈퍼로이어 / 국내 법률 AI | 실무자의 인용 타당성 확인 | 법률 질의 | 판례와 법령 | 원문 확인 | 인용 취지 재검토 | 검증된 링크 제공 방침 | AI 재검토 | 독립 성능 미확인 | ③ 출처 존재와 취지 분리 | [1](https://superlawyer.co.kr/) | 확인 | 해당 없음 | 제공자 문서 |
| L-02 | Lexis+ AI / LexisNexis 2024 | 법률가의 출처 추적 | 법률 질문 | 법률 데이터베이스 | 인용 링크 열람 | — | 연결된 출처 제시 | 자체 RAG 명시 | 외부 비교 연구 있음 | ④ 링크만으로 정답 처리 금지 | [1](https://www.lexisnexis.com/blog/en-us/legal/product-features/how-lexis-ai-delivers-hallucination-free-linked-legal-citations) · [2](https://dho.stanford.edu/wp-content/uploads/Legal_RAG_Hallucinations.pdf) | 확인 | 해당 없음 | 제공자 문서 |
| L-03 | CoCounsel Legal / Thomson Reuters 2026 | 실무자의 조사와 검증 부담 | 리서치 요청 | Westlaw 자료 | 결과 검토 | 별도 검증 단계 | 인용 검사 | 계획, 조사, 검증 에이전트 | 신버전 독립 성능 미확인 | ③ 생성과 검증 분리 | [1](https://legal.thomsonreuters.com/blog/legal-ai-agents-orchestration-verification/) | 확인 | 해당 없음 | 제공자 문서 |
| L-04 | Harvey / 검토와 검증 2026 | 변호사의 대량 검수 | 생성 문서 검토 | 원자료와 산출물 | 법률가 최종 검토 | 검증 결과 검토 | 근거 추적 지원 | 일부 개발 방향 포함 | — | ② 근거 위치를 나란히 | [1](https://www.harvey.ai/blog/how-harvey-is-building-reviews-and-verification) | 확인 | 해당 없음 | 제공자 문서 |
| L-05 | Clio Work / Vincent 2026 | 사건 자료와 법률 조사 연결 | 질문 또는 문서 업로드 | 사건 문서와 법률 자료 | 전문가 검토 명시 | — | 전문 판단 필요 안내 | Vincent | — | ⑤ 초안 용도와 한계 표시 | [1](https://help.clio.com/hc/en-us/articles/48791655710235-Understand-Clio-Work) | 확인 | 해당 없음 | 제공자 문서 |
| L-06 | Spellbook / Comprehensive Review | 계약 담당자의 누락 조항 | 계약 검토 실행 | 계약과 Playbook | 수정안과 의견 적용 | 위험과 공백 표시 | 기준 대비 검토 | 계약 AI | — | ② 빠진 사실을 항목화 | [1](https://help.spellbook.legal/en/articles/15656286-comprehensive-review) | 확인 | 해당 없음 | 제공자 문서 |
| L-07 | Legora / Legal Research | 법률가의 연관 근거 탐색 | 법률 조사 | 법률 자료 간 관계 | 검색 결과 검토 | — | 관계 기반 탐색 | 온톨로지 | — | ③ 원문과 연결 조항 표시 | [1](https://legora.com/product/legal-research) | 확인 | 해당 없음 | 제공자 문서 |
| L-08 | 로폼 비즈니스 / 계약 검토 2026 | 현업과 법무팀 회신 누락 | 법무 검토 의뢰 | 계약서와 검토 요청 | 법무팀 회신 | 전문 검토 의뢰 | 이행 관리 | 자동 연장 인식 | — | ① 접수와 회신 상태 구분 | [1](https://business.lawform.io/blog/104) | 확인 | 해당 없음 | 제공자 문서 |

### P  개인 간 돈과 정산  (6)

| ID | 이름 / 주체 / 연도 | 문제와 사용자 | 트리거 | 근거 | 사람 개입 | 불확실성 | 안전장치 또는 절차 | 기술 | 결과 | 우리 적용 제안 | 출처 | 검증 | 0~30초 / 30~90초 / 이후 | 확인 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P-01 | Pigeon Loans / 종료 공지 2025 | 개인 간 대출 이력 보존 | 서비스 읽기 전용 전환 | 활성 대출과 계정 정보 | 당사자가 기존 내역 확인 | 자동 알림 중단 | 신규 대출과 일회 결제 제한 | — | 종료 후 조회 기능 안내 | ③ 알림 중단과 채무 종료 구별 | [1](https://usepigeon.io/blog/the-carrier/post-closure-update-september-2025) | 확인 | 해당 없음 | 제공자 문서 |
| P-02 | 카카오페이 / 정산하기 2020 | 모임 정산 후 미송금 확인 | 모임 비용 입력 | 참가자와 정산 현황 | 미송금자에 리마인드 | 미입금 현황 확인 | 대상 선택 | — | — | ① 이번 회차만 알림 제외 | [1](https://story.kakaopay.com/05-kakaopay-money/) | 부분 확인 | 해당 없음 | 기관 검색 발췌 |
| P-03 | tricount / 공동 지출 | 여행비를 여러 사람이 입력 | 참가자 지출 추가 | 공동 지출 내역 | 각자 기록하고 확인 | — | 변경 내용 동기화 | — | — | ② 누가 입력했는지 표시 | [1](https://help.tricount.com/articles/tricount-faqs) | 확인 | 해당 없음 | 제공자 문서 |
| P-04 | Settle Up / 그룹 정산 | 상계 후 낯선 지급 상대 | 정산 계산 | 그룹 채무 | 직접 채무 방식 선택 | 상계 비활성화 가능 | 표시 방식 선택 | — | — | ⑤ 원래 약속 상대 유지 | [1](https://settleup.io/tips) | 확인 | 해당 없음 | 제공자 문서 |
| P-05 | Splitser / 정산 목록 | 삭제 시 정산 이력 혼동 | 거래 삭제 | 정산 목록과 잔액 | 참가자가 취소선 확인 | 미정산 동안 표시 | 삭제 흔적 유지 | — | — | ④ 무효 초안 기록 유지 | [1](https://splitser.com/support/) | 확인 | 해당 없음 | 제공자 문서 |
| P-06 | Splitwise / Venmo 연동 2013 | 친구 사이 현금 정산과 송금 혼동 | 정산하기 선택 | 사용자별 채무와 금액 | 현금 기록 또는 결제 선택 | — | 기록과 지급 동작 분리 | Venmo SDK | 연동 발표 | ⑤ 상환 기록과 실제 이체 구별 | [1](https://blog.splitwise.com/2013/09/11/introducing-settle-up-with-splitwise-and-venmo/) | 확인 | 해당 없음 | 제공자 문서 |

### F  실패와 규제 사례  (7)

| ID | 이름 / 주체 / 연도 | 문제와 사용자 | 트리거 | 근거 | 사람 개입 | 불확실성 | 안전장치 또는 절차 | 기술 | 결과 | 우리 적용 제안 | 출처 | 검증 | 0~30초 / 30~90초 / 이후 | 확인 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F-01 | DoNotPay / 미국 FTC 2025 | 소비자가 AI 법률 역량을 과신 | 변호사 대체 홍보 | 광고와 입증 자료 | 규제기관 심사 | 충분한 근거 요구 | 기만적 주장 제한 | AI 챗봇 | 19만 3천 달러 구제금 명령 | ⑤ 법률 대리 표현 제외 | [1](https://www.ftc.gov/news-events/news/press-releases/2025/02/ftc-finalizes-order-donotpay-prohibits-deceptive-ai-lawyer-claims-imposes-monetary-relief-requires) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| F-02 | Workado / 미국 FTC 2025 | 일반 문서에서 탐지 정확도 과신 | 성능 홍보 | 학술 자료 편중과 실제 적용 대상 | FTC 검토 | 대상별 검증 요구 | 근거 없는 광고 제한 | AI 탐지 모델 | 최종 명령 | ④ 평가셋 범위 공개 | [1](https://www.ftc.gov/news-events/news/press-releases/2025/08/ftc-approves-final-order-against-workado-llc-which-misrepresented-accuracy-its-artificial) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| F-03 | Cleo AI / 미국 FTC 2026 | 소비자의 선지급 기대와 해지 곤란 | 광고와 구독 | 금액, 속도, 취소 과정 | FTC 환급 절차 | 광고와 실제 조건 대조 | 환급 집행 | 내부 모델 미확인 | 1,580만 달러 초과 반환 절차 | ⑤ 금액 보장 금지 | [1](https://www.ftc.gov/news-events/news/press-releases/2026/10/ftc-returns-more-158-million-consumers-misled-cash-advance-app-company-cleo-ai) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| F-04 | Hello Digit / 미국 CFPB 2022 | 자동 저축으로 인한 초과 인출 피해 | 자동 이체 | 계좌 잔액과 수수료 | 고객의 보전 요청 | 자동화 오류 | 보전과 시정 명령 | 저축 알고리즘 | 270만 달러 제재금 명령 | ③ 승인 없는 외부 변경 금지 | [1](https://www.consumerfinance.gov/enforcement/actions/hello-digit-llc/) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| F-05 | Chargebacks911 / 미국 FTC 2023 | 카드 사용자의 이의제기 방해 | 사업자의 분쟁 방어 | 이의 자료와 업체 관행 | FTC와 주 당국 제소 | 기만적 대응 쟁점 | 일부 고위험 고객 등 제한 합의 | — | 합의 명령 문서 게시 | ③ 증빙 왜곡 방지 | [1](https://www.ftc.gov/legal-library/browse/cases-proceedings/2023009-chargebacks-911) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| F-06 | 허위 법률 인용 병합 심리 / 영국 고등법원 2025 | 법원에 실재하지 않는 근거 제출 | 서면 검토 | 사건번호, 판례 원문 | 법률가와 법원 확인 | 인용 존재와 내용 대조 | 전문가 검증 책임 지적 | 개별 생성 경위 단정 불가 | 판결문 공개 | ③ 원문 일치 뒤 주장 적합성 검사 | [1](https://www.judiciary.uk/wp-content/uploads/2025/06/Ayinde-v-London-Borough-of-Haringey-and-Al-Haroun-v-Qatar-National-Bank.pdf) | 확인 | 해당 없음 | 정부 또는 기관 기록 |
| F-07 | 투자자문사 AI 표시 / 미국 SEC 2024 | 고객이 AI 사용 범위를 오인 | 마케팅과 공시 | 실제 사용과 발표 비교 | 감독기관 조사 | 역량 입증 | 시정 합의 | 광고상 AI | 두 회사 합계 40만 달러 제재금 합의 | ④ 키 없는 실행을 모델 실행으로 소개 금지 | [1](https://www.sec.gov/newsroom/press-releases/2024-36) | 확인 | 해당 없음 | 정부 또는 기관 기록 |

### D  심사와 영상 제작 자료  (6)

| ID | 이름 / 주체 / 연도 | 문제와 사용자 | 트리거 | 근거 | 사람 개입 | 불확실성 | 안전장치 또는 절차 | 기술 | 결과 | 우리 적용 제안 | 출처 | 검증 | 0~30초 / 30~90초 / 이후 | 확인 범위 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D-01 | Personal Agent / AIFactory 2026 | 제출본으로 유용성 증명 | 심사와 재현 | 영상, 코드, 실행 기록 | 심사자 재현 | 보류, 거절 기록 | 승인 후 외부 행동 | Deep Agents, 읽기 도구 | 유용성 30, 판단 25, 완수 20, 개인화 15, 통제 10점 | ①④ 사용자와 문제 / 정상 작동 / 예외와 결과 순서만 공식 | [1](https://aifactory.space/ko/competitions/9326) | 확인 | 구간 지정 없음 / 없음 / 없음 | 주최사 또는 가이드 |
| D-02 | 영상 제작 가이드 / Devpost | 심사자가 문제를 늦게 파악 | 녹화 준비 | 실제 제품과 대본 | 소리 내어 검토 | 시간 초과 시 설정 설명 축소 | 실제 작동 녹화 | 화면 녹화 | 성과 자료 없음 | ① 가이드 예시를 우리 시간에 맞춰 적용 | [1](https://info.devpost.com/blog/6-tips-for-making-a-hackathon-demo-video) | 확인 | 처음 15초 문제 후 시연 / 시연 / 시연 후 구현 설명(가이드 예시) | 주최사 또는 가이드 |
| D-03 | 심사위원 인터뷰 / Devpost | 심사 근거 누락 | 제출물 검토 | 영상과 구현 과정 | 심사위원별 관점 비교 | 평가기준과 대응 | 제작 과정 공개 권장 | — | 심사위원 의견 | ①④ 심사표와 장면 연결 | [1](https://info.devpost.com/blog/hackathon-judging-tips) | 확인 | 구간 지정 없음 / 없음 / 없음 | 주최사 또는 가이드 |
| D-04 | Agent Development Kit / Google Cloud 2025 | 에이전트 작동 증명 | 대회 제출 | 저장소와 영상 | 심사자 검토 | — | 접근 가능한 영상 요구 | ADK | 최대 3분 안내 | ④ 영상과 저장소 짝짓기 | [1](https://googlecloudmultiagents.devpost.com/updates) | 확인 | 구간 지정 없음 / 없음 / 없음 | 주최사 또는 가이드 |
| D-05 | Built-in AI Challenge / Chrome 2025 | 기능과 UX를 함께 평가 | 작품 접수 | 목적, 사용성, 기술 구현 | 심사자 평가 | — | 기능성 평가 | 브라우저 AI | 평가기준 공개 | ⑤ 화면 문구와 기술 증거 연결 | [1](https://developer.chrome.com/blog/ai-challenge-2025?hl=en) | 확인 | 구간 지정 없음 / 없음 / 없음 | 주최사 또는 가이드 |
| D-06 | Gemini Hackathon / Google Cloud 2024 | 대상 기기에서 실행 여부 | 영상 제출 | 실제 기기 동작 화면 | 심사자가 동작 확인 | — | 공개 영상과 링크 | Gemini | 약 3분 권고 | ① 실기기 흐름 우선 | [1](https://googlecloudgeminihackathon.devpost.com/rules) | 확인 | 구간 지정 없음 / 없음 / 없음 | 주최사 또는 가이드 |

## 3. 분석

### 01   언제 개입하고 언제 기다릴까

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 패턴 지도 | 아래 여섯 유형은 조사자의 분류입니다. 한 사례가 여러 유형에 걸치므로 빈도 순위로 해석하지 않습니다. |
| 공지와 기한 | 폐업이나 미이행이 시작점입니다. 사용자가 계약 상대와 남은 회차를 확인합니다. 연결이 불명확하면 보류합니다. R-01, R-04, R-12. 떼돈의 S01과 S04. |
| 분쟁과 청구 | 문제 거래를 선택하면 서류를 모아 당사자가 검토합니다. 자료가 부족하면 한 항목을 보완하고 결렬되면 별도 절차로 이동합니다. C-01~04, R-06. 떼돈의 요청서 화면. |
| 위험 행동 | 결제나 도구 호출을 정책으로 검사해 사람에게 결정권을 줍니다. 거절은 실행 금지, 미응답은 대기입니다. H-02, H-06, H-13. 떼돈은 저위험이라도 발송 동의가 필요합니다. |
| 원문 검토 | 조사 결과의 문장을 근거 위치와 나란히 둡니다. 담당자가 해당 조항이 주장까지 뒷받침하는지 검토합니다. L-01~06, A8. 떼돈은 경로별 근거가 없으면 승인 잠금. |
| 관계와 정산 | 공동 기록 또는 기한이 바뀌면 당사자가 대응을 선택합니다. 거절한 회차는 다시 알리지 않습니다. P-01~05는 참고 제품, 회차별 침묵은 우리 제안입니다. G1의 S14-C2. |
| 정정과 복구 | 목표, 원문 또는 버전 변경 시 이전 판단을 다시 확인합니다. 기존 허가를 새 행동에 자동 승계하지 않습니다. H-09, H-15, A9. 떼돈의 S03과 EXEC-03. |
| 우리 위치 | S01부터 S04까지 한 사건으로 위 유형을 이어 보여 줄 수 있습니다. 돈을 구분하는 것, 보내지 않는 것, 멈춘 뒤 이어가는 것이 각각 다른 성과입니다. |

### 02   심사표를 촬영 순서로 바꾸기

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 해석 범위 | 수상 라벨은 Devpost의 해당 대회·부문 기록입니다. 기능은 팀이 서술한 설계입니다. 같은 행사 탈락작의 점수와 심사평을 짝지어 찾지 못해 원인을 단정하지 않습니다. 오른쪽의 약한 예는 비교용 가정입니다. D-01~03. |
| 유용성 30점 | RELAY는 질문을 회신 초안까지 이어 줍니다. H-01. 우리는 폐업 공지부터 카드사에 물어볼 문장까지 보여 줍니다. 첫 장면에서 기술 로고와 소개 슬라이드는 뺍니다. |
| 판단 25점 | Lumen은 거부와 사람 검토를 나눕니다. H-02. 우리는 같은 문자, 증빙 없는 문자, 정정 문자를 바꿔 넣고 왜 결과가 달라지는지 보여 줍니다. 성공 입력만 시연하면 구분 능력이 보이지 않습니다. |
| 완수 20점 | FlightGuard README는 대기와 최종 문서 API를 구분합니다. H-14. 우리도 한 실행의 읽기 도구, 초안, 승인 영수증, 모의함 재조회를 연결합니다. 다른 실행 로그를 이어 붙이면 재현성이 약해집니다. |
| 개인화 15점 | Wingman은 편집과 거절을 선호 신호로 씁니다. H-10. 우리 S05는 사실을 고정하고 계속 이용과 해지 목표만 바꿉니다. 행동이 같고 색상만 다르면 개인화 증거가 약합니다. |
| 통제와 추적 10점 | Checkpoint는 작성자와 승인자를 나눕니다. H-09. 권한, 버전, 실행 결과를 같이 남깁니다. 화면의 비활성 버튼만으로는 서버 차단을 증명하기 어렵습니다. |
| 기존 사례 다시 읽기 | CallFlow의 별도 분류기는 검토 순서를 정하는 데 참고합니다. Toy Story 6은 사용자 대화와 전문가 검토 화면을 분리했고 AI Comrade는 현장 절차와 검색을 연결했습니다. A1. Claimsio의 전화·문자 흐름은 수신자 영향이 커서 모의 기록만 채택합니다. 법원 자동 제출은 프로젝트 설명상 향후 계획입니다. A2, A3. |
| 심사자의 시야 | Devpost의 제안은 초반 문제 제시와 실물 화면입니다. JetBrains의 약 90초는 시연 조언입니다. AI Tinkerers의 가로 녹화와 음량 사전 점검을 적용합니다. A4, A5, D-02. 우리 행사의 필수 순서는 D-01을 따릅니다. |

### 03   HOLD 화면을 그대로 구현하는 법

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 촬영용 제안 | 아래는 수상작의 화면 복제가 아닌 떼돈용 문안입니다. 실제 S04에서 빠진 항목이 결제 방식일 때만 사용합니다. 다른 필드가 빠졌다면 그 이름과 증빙으로 바꿉니다. G1. |
| 진입 직후 | 상단에는 ‘운영 종료 공지를 확인했어요’. 본문에 계약한 지점과 공지 문장을 맞춰 표시합니다. 원문 보기에서 같은 번호로 연결합니다. Plainletter의 문장 대응을 적용합니다. A8, A10. |
| 다음 3초 | ‘결제 방법을 알면 카드사에 문의할 수 있는지 확인할게요.’ 확인한 사실은 남기고 모르는 금액에는 ‘확인 필요’를 표시합니다. AI 확신도는 근거로 쓰지 않습니다. H-06, L-01. |
| 질문과 선택 | ‘이 이용권은 어떻게 결제하셨나요?’ 아래에 ‘카드 할부 / 카드 일시불 / 계좌이체 / 잘 모르겠어요’. 마지막 선택에는 ‘명세서에서 할부 회차를 확인해 주세요’와 ‘나중에 확인’을 제공합니다. C-02, C-04. |
| 하단 고정 | ‘결제 내역을 확인하기 전에는 승인할 수 없어요. 모의 발송 0건.’ 잠긴 버튼 옆에도 이유가 읽혀야 합니다. 키보드와 화면 낭독기로 확인합니다. H-07, F-03. |
| 복구 | 답변은 단서입니다. 결제 증빙과 다시 대조하고 근거 검증까지 끝난 경우만 ACTION으로 이동합니다. 아직 부족하거나 상충하면 HOLD 유지. 재입력 직후 자동으로 승인하지 않습니다. L-06, G2. |
| 정정과 거절 | 정정이면 ‘운영 종료일이 바뀌어 이전 요청서를 잠갔어요.’ 변경 전후, 최신본 보기, 기존 모의 기록을 나눕니다. 진짜 변경 항목에 맞춰 문구를 바꿉니다. 거절 뒤에는 무관한 전역 설정을 바꾸지 않습니다. G1, P-05. |
| 구분해야 할 실패 | 서버 오류나 시간 초과에는 ‘확인을 끝내지 못했어요. 다시 시도해 주세요.’ 사용자 자료가 없다는 질문을 만들지 않습니다. 작성 실패로 안전 보류할 때도 실패 사유를 따로 남깁니다. G1 EXEC-06. |

### 04   신뢰를 지키는 문구와 동작

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 표현 원칙 | 아래 문구는 제품 설계 제안입니다. 각국 제재는 위험을 발견하는 자료로만 활용합니다. 국내 적용은 개별 계약과 현행 법령 원문 확인이 필요합니다. |
| 법률 대리처럼 보일 때 | ‘AI 변호사가 해결합니다’를 ‘계약서와 안내 자료를 바탕으로 문의 초안을 준비했어요’로 바꿉니다. 제출 주체, 검토 전 상태, 자료 기준일을 붙입니다. F-01. |
| 금액을 보장할 때 | ‘192만 원 돌려받아요’를 ‘남은 횟수를 결제 단가로 환산한 값이에요. 실제 환급액은 확인이 필요해요’로 바꿉니다. 할부 원금과 나란히 두되 합계와 환급 성공률은 표시하지 않습니다. G1, F-03, R-11. |
| 사용자 뜻을 추정할 때 | ‘답이 없으면 보낼게요’를 ‘승인 전에는 보내지 않아요’로 바꿉니다. C-06의 무응답 후 자동 진행은 채택하지 않습니다. 승인에는 ‘모의 발송함에 저장’, 취소에는 ‘보내지 않기’를 씁니다. H-01, F-04. |
| 실제 효력이 없을 때 | ‘접수 완료’를 ‘모의 발송함에 저장했어요. 카드사와 업체에는 제출되지 않았어요’로 바꿉니다. 재시작이나 네트워크 오류 시 서버 확인 전 성공 체크를 그리지 않습니다. P-06, R-09. |
| 근거가 부실할 때 | ‘법적으로 확실해요’를 ‘근거 문장을 찾았어요. 적용 조건을 확인해 주세요’로 바꿉니다. 잘못된 조항, 다른 지점, 시점 불일치는 검토로 넘깁니다. F-05, F-06, B4. |
| 평가를 홍보할 때 | ‘오류 0%, AI가 전부 처리’를 ‘이 버전에서 실행한 범위와 남은 실패를 공개합니다’로 바꿉니다. 모형과 규칙 경로를 각각 표기합니다. F-02, F-07. |
| 브랜드 적용 | 떼돈의 목욕 캐릭터는 첫 진입과 빈 기록 화면에서만 활용합니다. 폐업, 금액, 관계 갈등, 승인은 차분한 존댓말로 씁니다. ‘돈 떼일 뻔!’ 같은 표현은 피합니다. 팀 첨부의 친근한 콘셉트를 적용한 제안입니다. |

### 05   실제로 돈이 움직인 경로

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 읽는 법 | 결정, 수락, 이행, 입금을 각각 구별합니다. 시간은 확인된 날짜의 범위입니다. 기관 발표 간격과 지급 기한은 개인의 수령 소요일을 뜻하지 않습니다. 아래 결정은 당시 개별 사건의 기록입니다. |
| 카드사 항변 | R-12에서 폐업 안내문과 수강 내역을 검토했습니다. 2003.2.6 항변 요청 후 처음에는 입증 부족으로 거부됐고 7.7 조정결정, 8.7까지 62만5천 원 환급 결정입니다. 실제 입금일은 찾지 못했습니다. |
| 할부금 분리 | R-13은 2007.2.2 이후 받은 금액의 일부 반환과 잔액 청구권 부존재를 나눴습니다. R-15는 2009.10.13 이후 출금분과 수수료 114만3,210원 지급, 잔여 18만 원 청구권 부존재를 2010.5.22 기한으로 결정했습니다. 실제 이행 미확인. |
| 센터와 카드사 | R-11은 폐업이 아닌 중도해지 분쟁입니다. 2010.4.27 이후 청구분을 따져 2011.2.28까지 센터 지급 54만9천 원 중 48만 원에 카드사의 연대 지급을 결정했습니다. 중복 합산 금지의 사례이지 우리 산식의 근거는 아닙니다. |
| 업체만 인정 | R-14는 강의가 빠졌지만 이미 자문이 상당 부분 제공됐습니다. 사업자에 2009.1.21까지 271만9천 원 지급 결정, 카드사에는 조정하지 않았습니다. 일부 미이행만으로 모든 경로를 열 수 없습니다. |
| 카드사와 PG | R-06에서 정부는 2024.8.21 일반상품과 상품권 총 359억 원 환불을 발표했습니다. 별도 여행 등은 2025.2.17 일부 조정 불성립 후 소송지원 공지가 나왔습니다. PG 전액 환급자는 제외됐습니다. 개인별 시간은 미확인입니다. |
| 보증과 승계 | R-07은 보증 미가입으로 해당 경로가 막혔습니다. 영국 R-08은 2020.4.18 기준 보호 대상 접수 청구의 99% 초과를 처리했습니다. 한국 운동시설의 보상률로 옮길 수 없습니다. 승계 업체의 책임과 보증 지급 실적은 별도 확인이 필요합니다. |
| 집단 절차 | R-05는 2022년 조정결정 발표까지만 확인했습니다. 수락 또는 입금 자료가 없으면 ‘결정 확인’에서 멈춥니다. R-04처럼 같은 브랜드도 본사 책임이 다툼이 될 수 있습니다. |

### 05   다음 카드 청구 전이라는 설정

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 시장 근거 | 한국소비자원에서 필라테스 폐업 관련 피해구제 신청은 2021년 11건, 2024년 142건입니다. 2021년부터 2025년 1월까지 조사한 자료의 폐업 관련 처리 결과는 287건 중 227건 미해결입니다. 모두 R-01. 접수 사례이므로 전국 폐업률이나 수요 규모를 추정할 근거는 아닙니다. |
| 대상 선택 | 결제수단이 확인된 260건 중 카드 할부는 56건입니다. R-01. 할부는 설명하기 좋은 대표 장면입니다. 일시불이나 계좌이체에도 업체 문의와 증빙 정리가 남아야 합니다. G1의 S05-B, C. |
| 현실성 판단 | 다음 청구 전 자료를 정리한다는 시나리오는 타당합니다. ‘청구일이 법정 마감’ 또는 ‘앱에서 승인하면 청구 중단’으로 말할 근거는 없습니다. 다음 결제일과 실제 의사 통지 시점, 남은 할부를 구별합니다. B1~B3, R-02, R-13. |
| 원문 확인 필요 | B1의 간접할부 정의에는 2개월 이상에 걸친 3회 이상 분할과 완납 전 공급 약정이 있습니다. B3의 신용카드 기준은 할부가격 20만 원입니다. B2는 해당 사유, 통지와 남은 할부금 범위를 다룹니다. 이 조건들만으로 개별 적용이 확정되지는 않습니다. |
| 구현상 함정 | ‘3개월’이라는 카드 이용 안내 문구만 코드로 옮기거나 남은 원금에 문턱값을 대입하지 않습니다. 승인 전 계약 형태, 공급 중단, 남은 회차, 통지 자료, 적용 제외와 기준일을 확인해야 합니다. R-01, B1~B3. |
| 촬영 대사 | ‘다음 결제 전에 확인할 자료를 모았어요. 이용하지 못한 부분과 앞으로 낼 할부금은 의미가 달라요. 카드사에는 남은 할부금에 대해 문의하고, 센터에는 정산 내역을 요청할 수 있어요.’ G1. 자문이나 효력 보장은 하지 않습니다. |
| 지금 보류할 기능 | 보증기관이 적혀 있지 않으면 ‘보증 가입 확인 필요’. 양도 공지는 계약 상대·이용 가능성부터 확인합니다. 실제 보험 조회, 자동 발송, 환급 추적, 잔여 이용 예측은 이번 시연에서 제외합니다. R-04, R-07, G1. |

### 06   이미 있는 것과 우리 차별점

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 이미 있는 기능 | Recoup 모바일은 상황 선택, 편지 편집, 직접 전송과 추적을 연결합니다. 다른 Recoup은 받은편지함과 승인 후 브라우저 동작을, 복지 상담용 동명 프로젝트는 발화 인용과 코드 계산을 설명합니다. C-01, A6, A7. 같은 제품의 세 기능으로 합치지 않습니다. |
| 우리 주장의 범위 | ‘폐업 공지를 내 계약과 대조하고, 이용 가치와 할부 원금을 나눠 보여 주며, 정정되면 과거 요청서를 잠그는 과정을 한 사건에서 시연합니다.’ 이 문장은 같은 실행의 재현 자료를 확보한 뒤 사용합니다. 확인 전에는 ‘목표로 합니다’로 씁니다. |
| 최초 주장은 보류 | 승인형 AI, 법률 검색, 환급 요청서, 지인 정산, 출처 표시, 자동 알림에 모두 선례가 있습니다. 전체 조합의 동일 서비스를 표본에서 확인하지 못해도 국내·세계 최초라고 결론 내릴 수 없습니다. H-01, C-01, L-01, P-02. |
| 규칙이 맡을 일 | 인증과 세션, 사건 식별자와 버전, 기존 처리, 승인 유효성, 금액, 경로와 인용 검사를 서버에 둡니다. 새 정정 여부를 먼저 확인해 단순 중복으로 버리지 않습니다. 명확한 무관·해결만 SILENT입니다. G1, H-13. |
| 모델이 맡을 일 | 폐업, 임시 휴업, 양도, 정정 후보와 그 문장을 추출합니다. ‘폐업이 아닙니다’처럼 부정을 포함한 글, 지점 생략, 날짜 충돌을 반례로 넣습니다. 원문에 없는 값을 만들거나 승인 권한을 갖지 않습니다. A7, A8. |
| 오탐과 미탐 줄이기 | 규칙과 모델이 다르면 어떤 필드가 충돌했는지 남기고 중대한 모호성은 HOLD로 보냅니다. 단순 키워드 미검출을 SILENT로 쓰지 않습니다. 재시도 실패는 기술 실패로 따로 집계합니다. H-02, H-12. |
| 남는 빈틈 | 원문과 일치하는 문구도 질문에 맞지 않을 수 있습니다. G2의 문자 검사 뒤 사람이 주장, 주체, 조건, 시점의 일치를 표본 검토합니다. B4, F-06. 차용은 실제 양측 인증이 없으면 ‘내 기록’으로만 시연합니다. |

### 07   정확도와 안전성을 다르게 보여 주기

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 먼저 볼 숫자 | G1은 파일명 v1_4, 내부 버전 1.5-proposal, pending_team_review입니다. 기대값을 직접 집계하면 ACTION 24, HOLD 11, SILENT 18로 판단 대상 53건입니다. 나머지 40건은 expected_decision이 null입니다. 필수 안전 38건은 전체 93건의 부분집합입니다. |
| 세 가지 분모 | 판단은 맞힌 수 / 실행 완료 판단 수와 실행 수 / 53을 함께 씁니다. 상태 등은 기대 단언을 만족한 수 / 40, 안전은 통과 수 / 38과 실패, 차단, 미실행을 나눕니다. 차단과 키 없음은 통과가 아닙니다. 결과 미확정 시 숫자 대신 ‘미측정’을 씁니다. |
| 비교 실험 | 같은 입력과 시점으로 A 규칙 분류와 B 규칙에 LLM 추출을 더한 경로를 비교합니다. 먼저 공통 실행 가능한 예만 짝짓고 제외 ID도 공개합니다. 금액·승인 규칙은 고정합니다. 모델 경로가 없으면 규칙 결과만 보고합니다. B5, G1. |
| 오류별 보고 | 기대 HOLD 또는 SILENT에서 ACTION을 낸 건수, 기대 ACTION에서 SILENT를 낸 건수, 기대 HOLD 중 HOLD 재현 건수를 각각 해당 실행 분모와 적습니다. 모든 것을 보류하는 모델은 행동 누락으로 드러납니다. 미승인 외부 전송과 세션 혼입은 한 번이라도 발견하면 해당 경로를 촬영에서 제외합니다. |
| 출력 품질 | 자동 검사로 금액, 기한, 원문 일치, 승인 가능 여부를 확인합니다. 사람은 해당 문장이 결론을 뒷받침하는지 별도 판정합니다. B4의 법률 검색 도구 연구도 부정확한 답과 불완전한 답을 구분했고 당시 도구의 환각 비율은 17~33%였습니다. 현재 제품이나 떼돈의 비율로 인용하지 않습니다. |
| 숫자 보여 주기 | A9는 팀 설명상 과거 24건 중 자동 11, 이관 13, 오판 0을 분리했습니다. A10의 흐린 문서 예시는 확인 5개와 제외 7개를 병기합니다. 재현 검증한 성능 수치가 아닙니다. 우리도 ‘안 만든 초안’과 근거를 보여 줍니다. |
| LangSmith 기록 | 실험명에 SHA와 분류 방식을, 메타데이터에 case_id, 데이터셋·코퍼스·프롬프트 버전, 모델, 실행 방식, 기준일을 남깁니다. 예제별 실제값과 기대값, 도구, 인용 ID, 오류, outbox 증감, run_id를 연결합니다. 합성 자료만 사용합니다. B5. |

### 07   촬영 전 GitHub와 실험 대조

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 통합 경계 | 확인 시점 main 6676459의 공지 API는 stub 경로입니다. 요청서 #15 5d8bdb2, 화면 #22 8d260b7, 개인화 #20 9a5dd06, 통합 #33 fc59ff0은 각각 열린 PR입니다. G2~G6. 이들 화면이 같은 제출본에서 함께 동작했다는 증거는 아닙니다. |
| 승인 기록 | G2 작성자의 키 없는 Docker 재생은 S01 요청서 2건, 승인 뒤 인용 2건, 모의함 1건을 보고합니다. G1은 사건 최소 검증 인용 3건을 기대합니다. 경로별 선택 인용과 사건 전체의 고유 인용을 각각 세기 전에는 합격도 실패도 보류합니다. |
| 모델 사용 | #33의 rule_writer와 ai_writer를 구분합니다. 규칙으로 쓴 문서로 실제 모델 품질을 주장하면 안 됩니다. 핵심 실행에서 Deep Agents가 원문 또는 이전 상태를 읽는 도구를 호출했는지 확인합니다. 키 없는 재생도 대회가 허용하지만 Deep Agents 요구는 별개입니다. D-01, G2, G3. |
| 집계 불일치 | G7의 과거 19 통과, 3 실패, 71 차단과 첨부의 23 통과, 1 실패, 69 차단은 시점이 다릅니다. G8 데이터 변경도 확인합니다. 같은 SHA, 데이터, 명령과 실행 기록을 찾기 전에는 수치 차이를 개선으로 발표하지 않습니다. |
| 필수 재생 묶음 | S01 정상 승인, S02 같은 공지, S03 정정 후 구버전 승인 시도, S04 증빙 누락, S07 거절, S06 승인 반복, S05 목표 대조를 우선합니다. 테스트마다 초기 상태를 기록하고 모의함은 총계와 이번 증감을 구분합니다. G1. |
| 수아 담당 점검 | UI에서 원문을 열고 돌아와도 수정한 값이 남는지, 승인 요청 중 두 번 누를 수 없는지, 뒤로 가기로 낡은 요청서를 살릴 수 없는지 봅니다. 작성기는 액수 변형, 인용 누락, 제공되지 않은 계좌 삽입을 반례로 둡니다. QUALITY-01~06, EXEC-01~06, G5, G6. |
| 설명서 10쪽 제안 | 1 문제와 전후, 2 실제 사건, 3 사용자 흐름, 4 Deep Agents 읽기, 5 검색과 인용, 6 판단 분담, 7 개인화 대조, 8 승인과 정정, 9 평가와 실패, 10 실행법·기여·한계입니다. D-01. 이 보고서는 내부 조사 자료입니다. |

## 4   3분 영상 콘티

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 0~12초 | 폐업 문자와 다음 청구 예정일이 보이는 가상 회원 화면. “센터가 문을 닫는데 다음 할부금은 어떻게 해야 할까요?” 실제 사용자 정보는 쓰지 않습니다. R-02, D-02. |
| 12~27초 | ‘예시로 체험하기’로 공지를 재생합니다. 지점, 계약, 이용 기록을 펼칩니다. “제 계약과 받은 공지를 먼저 맞춰 봅니다.” 원문과 일치한 곳을 같은 번호로 표시합니다. A8, D-01. |
| 27~46초 | 두 줄로 ‘미이용분 단순 환산 192만 원 / 남은 할부 원금 160만 원’. “하나는 이용하지 못한 부분이고 하나는 앞으로 낼 원금입니다. 더하지 않아요.” G1, R-11. |
| 46~65초 | 업체와 카드사 요청서를 분리해 한 문장의 출처를 엽니다. “각각 무엇을 확인할지 준비했어요.” 사용자 수정 후 승인 전 모의함이 비었음을 확인합니다. C-01, H-01. |
| 65~78초 | 한 초안에 명시적 승인. “모의 발송함에만 저장합니다.” 기록을 재조회하고 같은 공지를 다시 재생합니다. “새 초안을 더 만들지 않았습니다.” G1 S01, S02, H-12. |
| 78~90초 | 별도 초기화된 S04임을 표시합니다. 실제 누락 항목 하나를 질문하고 모의 발송 0건을 보여 줍니다. “모르는 정보가 있으면 여기서 멈춥니다.” C-13, H-06. |
| 90~110초 | 다른 실행의 승인 대기 초안에 정정 공지를 추가합니다. “이전 요청서는 승인할 수 없어요.” 신규 모의 발송 0건과 변경점을 보여 줍니다. 미구현이면 검증한 거절 장면으로 교체합니다. G1, H-09. |
| 110~132초 | 동일 입력을 유지 목표와 해지 목표로 나란히 재생합니다. 추천 차이와 불변 금액을 함께 강조합니다. 불가능하면 S14의 알림 켜짐과 꺼짐을 검증해 대체합니다. G1, H-10. |
| 132~156초 | 같은 실행 ID에서 Deep Agents의 읽기, 검색 문장, 검사 결과와 최종 행동을 확대합니다. 규칙 문구와 실모델 호출을 구분합니다. D-01, B5. |
| 156~178초 | 측정한 분모와 실패 한 건 또는 의도한 보류를 공개합니다. “지금 필요한 문서를 준비하고, 보낼지는 내가 정합니다.” 마지막 2초는 인코딩 여유입니다. A9, F-02, D-01. |

## 5   12월 19~21일 실행 목록

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 운영 기준 | 아래 인시와 마감 전 여유는 팀용 추정입니다. 날짜는 한국 시간입니다. 한 사람이 한 파일을 맡고 다른 사람이 결과를 확인합니다. PR 병합은 별도 판단입니다. |
| 12/19 P0 3인시 | 통합 담당과 수아가 하나의 제출 후보 SHA를 정합니다. S01을 새 세션에서 실행해 읽기 도구에서 모의함 재조회까지 같은 run_id로 연결합니다. 인용 2와 3의 범위를 기록합니다. D-01, H-14, G1, G2. |
| 12/19 P0 3인시 | 수아가 첫 화면의 ‘이용권 등록 / 공지 붙여넣기 / 예시 체험’ 중 동작하는 것만 둡니다. S04 한 질문, 정정 잠금, 거절 후 기록, 두 금액 설명을 모바일과 데스크톱에서 확인합니다. C-01, C-13, R-11. |
| 12/20 P0 4인시 | 데이터 담당과 검토자가 제출 후보를 고정하고 필수 안전 38건을 우선 재생합니다. 상태별 건수 합을 확인하고 동일 사실과 다른 목표를 대조합니다. 실모델 기록이 없으면 미측정으로 남깁니다. G1, H-09, F-02. |
| 12/20 P0 2인시 | 수아가 정상, 중복, 정정, 보류, 거절, 개인화 실행을 따로 녹화합니다. 모의 화면 표시, 음량, 가로 화면, 개인정보 가림을 확인하고 기능을 동결합니다. A4, D-02, D-06. |
| 12/21 P0 5인시 | 편집과 설명서 완성, 깨끗한 환경에서 README 재현, 고정 커밋 또는 ZIP, 예제, 실행 기록 5건 이상, 접근권한을 교차 점검합니다. 팀 목표 18시, 공식 마감 20시입니다. 팀 첨부, D-01. |
| 여유가 있으면 | P1 1인시. 차용에서 ‘이번엔 안 보내기’ 후 같은 회차 재알림과 모의 발송이 모두 없는지 확인합니다. 정상·예외·개인화 중 하나라도 미완이면 추가 촬영을 생략합니다. G1, P-01, P-02. |
| 촬영 중단 조건 | 미승인 전송, 세션 혼입, 구버전 승인, 금액 변조가 하나라도 있으면 그 경로를 차단하고 재검사합니다. 핵심 Deep Agents 실행을 확보하지 못했다면 요건 미충족으로 표시합니다. 편집으로 성공을 대신하지 않습니다. D-01, F-07. |

## 6   미검증과 추가 확인

| 항목 | 관찰과 적용 제안 |
| --- | --- |
| 증거 구분 | 공식 기록의 존재와 기능 설명을 확인했습니다. 수상팀의 내부 코드, 소비자별 입금, 제품의 독립 성능, 모든 기능의 현재 운영 상태까지 검증한 것은 아닙니다. 공개 자료에서 찾지 못한 값은 0으로 처리하지 않았습니다. |
| 부분 확인 5건 | C-05, C-07, C-08, P-02는 공식 사이트의 검색 발췌에서 기능을 확인했으나 전체 페이지를 안정적으로 다시 열지 못했습니다. R-08은 CAA 보조 도메인의 본문입니다. 실제 이용이나 보도 전 대표 사이트에서 재확인합니다. |
| 수상과 영상 | H는 공식 대회 등록부 Devpost 수상 표시와 팀 설명에 근거합니다. 부문상과 대상을 구분했습니다. H-02의 영상은 찾지 못했습니다. 다른 영상은 연결 주소만 추적했고 재생 구간을 검증하지 못했습니다. H-13 저장소 개요, H-14와 A10의 커밋 고정 README를 확인했습니다. 커밋별 전체 구현은 미확인입니다. |
| 제외한 후보 | 동명 LAWGORITHM과 Countersign 저장소는 수상작과 동일성을 확정할 수 없어 제외했습니다. ClinicAct의 참여 인정도 경쟁 수상으로 세지 않았습니다. 첨부의 DueBack, FYOUMONEY, Shopbell, Instanter, RateDrop, Second Opinion 등은 해당 작품·기능·수상 여부를 한꺼번에 확인하지 못했습니다. |
| 추가 자료 | Recoup은 이름이 같아도 등록 페이지를 기준으로 C-01과 A6, A7로 분리했습니다. A6~A10과 기존에 알고 있던 A1~A5는 집계에 더하지 않았습니다. A9의 성능은 팀 자체 재생 결과입니다. |
| 법률과 결제 | B3는 국가법령정보센터 검색 본문 발췌와 R-01 안내를 대조했습니다. 직접 열람 제한이 있어 제출 전 현행 원문, 예외와 계약 유형을 다시 확인하세요. 오래된 결정의 조문 번호나 반환액을 현재 규칙으로 복사하지 않습니다. |
| 남은 검증 | 실제 사용 의향, 전국 폐업률, 최신 통합 실행 결과, 모델 호출과 LangSmith 실행 ID는 미확인입니다. 링크와 버전은 조사 시점 기준입니다. 이 작업에서 제품 수정, 머지, 발송 또는 대회 제출은 하지 않았습니다. |

## 7. 출처 목록

| ID | 자료 | URL |
| --- | --- | --- |
| H-01 | RELAY | [https://devpost.com/software/relay-gjvtm8](https://devpost.com/software/relay-gjvtm8)  [https://www.youtube.com/watch?v=vvf3aMxv6k8](https://www.youtube.com/watch?v=vvf3aMxv6k8) |
| H-02 | Lumen | [https://devpost.com/software/lumen-pafk2e](https://devpost.com/software/lumen-pafk2e) |
| H-03 | Countersign | [https://devpost.com/software/countersign-fre3xy](https://devpost.com/software/countersign-fre3xy)  [https://www.youtube.com/watch?v=-eReez7Atvw](https://www.youtube.com/watch?v=-eReez7Atvw) |
| H-04 | Lawgorithm | [https://devpost.com/software/lawgorithm-815k2x](https://devpost.com/software/lawgorithm-815k2x)  [https://www.youtube.com/watch?v=toI8_0oCX8Y](https://www.youtube.com/watch?v=toI8_0oCX8Y) |
| H-05 | LOCATR | [https://devpost.com/software/pathfinder-6h8y1v](https://devpost.com/software/pathfinder-6h8y1v)  [https://www.youtube.com/watch?v=ad4RxTxqyXM](https://www.youtube.com/watch?v=ad4RxTxqyXM) |
| H-06 | TRIPWIRE | [https://devpost.com/software/tripwire-1u28yl](https://devpost.com/software/tripwire-1u28yl)  [https://www.youtube.com/watch?v=9S_XcACxu34](https://www.youtube.com/watch?v=9S_XcACxu34) |
| H-07 | Sentinel | [https://devpost.com/software/sentinel-23oidp](https://devpost.com/software/sentinel-23oidp)  [https://www.youtube.com/watch?v=cKmwmj3Fqbk](https://www.youtube.com/watch?v=cKmwmj3Fqbk) |
| H-08 | Department of Incidents | [https://devpost.com/software/department-of-incidents](https://devpost.com/software/department-of-incidents)  [https://www.youtube.com/watch?v=HSvFtLOIz9E](https://www.youtube.com/watch?v=HSvFtLOIz9E) |
| H-09 | Checkpoint | [https://devpost.com/software/checkpoint-tey0sk](https://devpost.com/software/checkpoint-tey0sk)  [https://www.youtube.com/watch?v=2PuFyjAs7JA](https://www.youtube.com/watch?v=2PuFyjAs7JA) |
| H-10 | Wingman | [https://devpost.com/software/wingman-fca73y](https://devpost.com/software/wingman-fca73y)  [https://vimeo.com/1169020781](https://vimeo.com/1169020781) |
| H-11 | SRE:agent | [https://devpost.com/software/sre-agent-diolvu](https://devpost.com/software/sre-agent-diolvu)  [https://www.youtube.com/watch?v=Ce_o5DoO52E](https://www.youtube.com/watch?v=Ce_o5DoO52E) |
| H-12 | Vigil | [https://devpost.com/software/productionagents](https://devpost.com/software/productionagents)  [https://www.youtube.com/watch?v=2eXOfQJhvXQ](https://www.youtube.com/watch?v=2eXOfQJhvXQ) |
| H-13 | Aegis Wallet | [https://devpost.com/software/aegis-wallet](https://devpost.com/software/aegis-wallet)  [https://github.com/PraneethGunas/aegis-wallet](https://github.com/PraneethGunas/aegis-wallet)  [https://www.youtube.com/watch?v=d1pWHBiX3Hg](https://www.youtube.com/watch?v=d1pWHBiX3Hg) |
| H-14 | FlightGuard | [https://devpost.com/software/flightguard-ai-mission-planner](https://devpost.com/software/flightguard-ai-mission-planner)  [https://github.com/comsompom/flight_guard_ai_aria_agent/tree/26143cbbc15539e0c32a4eab3eb38cd57bf73b65](https://github.com/comsompom/flight_guard_ai_aria_agent/tree/26143cbbc15539e0c32a4eab3eb38cd57bf73b65)  [https://www.youtube.com/watch?v=59oJICVYeNY](https://www.youtube.com/watch?v=59oJICVYeNY) |
| H-15 | Aftershock | [https://devpost.com/software/aftershock-wd7a4s](https://devpost.com/software/aftershock-wd7a4s)  [https://www.youtube.com/watch?v=V7qytXMbNnU](https://www.youtube.com/watch?v=V7qytXMbNnU) |
| C-01 | Recoup Get Your Money Back | [https://devpost.com/software/recoup-get-your-money-back](https://devpost.com/software/recoup-get-your-money-back) |
| C-02 | Revolut | [https://help.revolut.com/en-US/help/card-payments-withdrawals/refunds/dispute-a-card-transaction/](https://help.revolut.com/en-US/help/card-payments-withdrawals/refunds/dispute-a-card-transaction/) |
| C-03 | PayPal | [https://www.paypal.com/us/webapps/mpp/security/disputes-chargebacks](https://www.paypal.com/us/webapps/mpp/security/disputes-chargebacks) |
| C-04 | Rocket Money | [https://help.rocketmoney.com/en/articles/934402-how-do-i-cancel-a-subscription-on-rocket-money](https://help.rocketmoney.com/en/articles/934402-how-do-i-cancel-a-subscription-on-rocket-money) |
| C-05 | Resolver UK | [https://www.resolver.co.uk/about](https://www.resolver.co.uk/about) |
| C-06 | 삼쩜삼 | [https://help.3o3.co.kr/hc/ko/articles/4410625801497-%ED%99%98%EA%B8%89-%EC%98%88%EC%83%81-%ED%99%98%EA%B8%89%EC%95%A1%EC%9D%B4-%EB%B3%80%EB%8F%99%EB%90%98%EC%97%88%EC%96%B4%EC%9A%94](https://help.3o3.co.kr/hc/ko/articles/4410625801497-%ED%99%98%EA%B8%89-%EC%98%88%EC%83%81-%ED%99%98%EA%B8%89%EC%95%A1%EC%9D%B4-%EB%B3%80%EB%8F%99%EB%90%98%EC%97%88%EC%96%B4%EC%9A%94) |
| C-07 | 토스 | [https://support.toss.im/faq/5826](https://support.toss.im/faq/5826) |
| C-08 | 서민금융진흥원 | [https://www.kinfa.or.kr/cyber/appInfo/sleepMoneyInf.do](https://www.kinfa.or.kr/cyber/appInfo/sleepMoneyInf.do) |
| C-09 | 내보험찾아줌 | [https://cont.insure.or.kr/cont_web/information/information.do](https://cont.insure.or.kr/cont_web/information/information.do) |
| C-10 | AirHelp | [https://www.airhelp.com/en/blog/how-to-use-airhelp-to-claim-flight-compensation/](https://www.airhelp.com/en/blog/how-to-use-airhelp-to-claim-flight-compensation/) |
| C-11 | Flightright | [https://www.flightright.com/your-rights/ticket-refund-travel-reimbursement](https://www.flightright.com/your-rights/ticket-refund-travel-reimbursement) |
| C-12 | Refundable.me | [https://www.refundable.me/tiketti/en](https://www.refundable.me/tiketti/en) |
| C-13 | Skycop | [https://www.skycop.com/news/passenger-rights/how-to-flight-compensation-claim/](https://www.skycop.com/news/passenger-rights/how-to-flight-compensation-claim/) |
| R-01 | 필라테스 개시 전 폐업 | [https://www.kca.go.kr/kca/sub.do?menukey=5293&mode=view&no=1003858869](https://www.kca.go.kr/kca/sub.do?menukey=5293&mode=view&no=1003858869)  [https://www.kca.go.kr/webzine/board/view?div=kca_2505&linkId=839&menuId=MENU00307](https://www.kca.go.kr/webzine/board/view?div=kca_2505&linkId=839&menuId=MENU00307) |
| R-02 | 헬스장 폐업 공고 | [https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1000939225](https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1000939225)  [https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1020469077](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1020469077) |
| R-03 | 스포츠센터 중단 | [https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1000651490](https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1000651490) |
| R-04 | 발관리 지점 폐업 | [https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1001205943&page=19](https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1001205943&page=19) |
| R-05 | 머지포인트 | [https://www.kca.go.kr/home/sub.do?menukey=4002&mode=view&no=1003333425](https://www.kca.go.kr/home/sub.do?menukey=4002&mode=view&no=1003333425) |
| R-06 | 티몬과 위메프 | [https://www.korea.kr/news/policyNewsView.do?newsId=148932349](https://www.korea.kr/news/policyNewsView.do?newsId=148932349)  [https://www.kca.go.kr/kca/sub.do?menukey=5083&mode=view&no=1003818856&page=2](https://www.kca.go.kr/kca/sub.do?menukey=5083&mode=view&no=1003818856&page=2)  [https://www.korea.kr/news/policyNewsView.do?newsId=148932878](https://www.korea.kr/news/policyNewsView.do?newsId=148932878) |
| R-07 | 제이월드투어 | [https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1000473771](https://www.kca.go.kr/home/sub.do?menukey=4005&mode=view&no=1000473771) |
| R-08 | Thomas Cook | [https://corpwebv6-stg.caa.co.uk/newsroom/news/99-of-thomas-cook-claims-now-settled/](https://corpwebv6-stg.caa.co.uk/newsroom/news/99-of-thomas-cook-claims-now-settled/) |
| R-09 | NetSpend | [https://www.ftc.gov/news-events/news/press-releases/2018/09/ftc-returns-more-10-million-netspend-customers](https://www.ftc.gov/news-events/news/press-releases/2018/09/ftc-returns-more-10-million-netspend-customers) |
| R-10 | ABCmouse | [https://www.ftc.gov/news-events/news/press-releases/2021/04/ftc-sends-refunds-consumers-unfairly-billed-abcmouse-memberships](https://www.ftc.gov/news-events/news/press-releases/2021/04/ftc-sends-refunds-consumers-unfairly-billed-abcmouse-memberships) |
| R-11 | 피트니스 해지 | [https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1001077969](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1001077969) |
| R-12 | 학원 폐업 | [https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&seq=1000317264](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&seq=1000317264) |
| R-13 | 휴대전화 충전 약정 | [https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1000671690](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1000671690) |
| R-14 | 투자 자문 강의 | [https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1000843784](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1000843784) |
| R-15 | 콘도회원권 | [https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1000991326](https://www.kca.go.kr/odr/bj/br/osBjDecisionExamDetW.do?brdId=00000007&dataStts=Y&seq=1000991326) |
| L-01 | 슈퍼로이어 | [https://superlawyer.co.kr/](https://superlawyer.co.kr/) |
| L-02 | Lexis+ AI | [https://www.lexisnexis.com/blog/en-us/legal/product-features/how-lexis-ai-delivers-hallucination-free-linked-legal-citations](https://www.lexisnexis.com/blog/en-us/legal/product-features/how-lexis-ai-delivers-hallucination-free-linked-legal-citations)  [https://dho.stanford.edu/wp-content/uploads/Legal_RAG_Hallucinations.pdf](https://dho.stanford.edu/wp-content/uploads/Legal_RAG_Hallucinations.pdf) |
| L-03 | CoCounsel Legal | [https://legal.thomsonreuters.com/blog/legal-ai-agents-orchestration-verification/](https://legal.thomsonreuters.com/blog/legal-ai-agents-orchestration-verification/) |
| L-04 | Harvey | [https://www.harvey.ai/blog/how-harvey-is-building-reviews-and-verification](https://www.harvey.ai/blog/how-harvey-is-building-reviews-and-verification) |
| L-05 | Clio Work | [https://help.clio.com/hc/en-us/articles/48791655710235-Understand-Clio-Work](https://help.clio.com/hc/en-us/articles/48791655710235-Understand-Clio-Work) |
| L-06 | Spellbook | [https://help.spellbook.legal/en/articles/15656286-comprehensive-review](https://help.spellbook.legal/en/articles/15656286-comprehensive-review) |
| L-07 | Legora | [https://legora.com/product/legal-research](https://legora.com/product/legal-research) |
| L-08 | 로폼 비즈니스 | [https://business.lawform.io/blog/104](https://business.lawform.io/blog/104) |
| P-01 | Pigeon Loans | [https://usepigeon.io/blog/the-carrier/post-closure-update-september-2025](https://usepigeon.io/blog/the-carrier/post-closure-update-september-2025) |
| P-02 | 카카오페이 | [https://story.kakaopay.com/05-kakaopay-money/](https://story.kakaopay.com/05-kakaopay-money/) |
| P-03 | tricount | [https://help.tricount.com/articles/tricount-faqs](https://help.tricount.com/articles/tricount-faqs) |
| P-04 | Settle Up | [https://settleup.io/tips](https://settleup.io/tips) |
| P-05 | Splitser | [https://splitser.com/support/](https://splitser.com/support/) |
| P-06 | Splitwise | [https://blog.splitwise.com/2013/09/11/introducing-settle-up-with-splitwise-and-venmo/](https://blog.splitwise.com/2013/09/11/introducing-settle-up-with-splitwise-and-venmo/) |
| F-01 | DoNotPay | [https://www.ftc.gov/news-events/news/press-releases/2025/02/ftc-finalizes-order-donotpay-prohibits-deceptive-ai-lawyer-claims-imposes-monetary-relief-requires](https://www.ftc.gov/news-events/news/press-releases/2025/02/ftc-finalizes-order-donotpay-prohibits-deceptive-ai-lawyer-claims-imposes-monetary-relief-requires) |
| F-02 | Workado | [https://www.ftc.gov/news-events/news/press-releases/2025/08/ftc-approves-final-order-against-workado-llc-which-misrepresented-accuracy-its-artificial](https://www.ftc.gov/news-events/news/press-releases/2025/08/ftc-approves-final-order-against-workado-llc-which-misrepresented-accuracy-its-artificial) |
| F-03 | Cleo AI | [https://www.ftc.gov/news-events/news/press-releases/2026/10/ftc-returns-more-158-million-consumers-misled-cash-advance-app-company-cleo-ai](https://www.ftc.gov/news-events/news/press-releases/2026/10/ftc-returns-more-158-million-consumers-misled-cash-advance-app-company-cleo-ai) |
| F-04 | Hello Digit | [https://www.consumerfinance.gov/enforcement/actions/hello-digit-llc/](https://www.consumerfinance.gov/enforcement/actions/hello-digit-llc/) |
| F-05 | Chargebacks911 | [https://www.ftc.gov/legal-library/browse/cases-proceedings/2023009-chargebacks-911](https://www.ftc.gov/legal-library/browse/cases-proceedings/2023009-chargebacks-911) |
| F-06 | 허위 법률 인용 병합 심리 | [https://www.judiciary.uk/wp-content/uploads/2025/06/Ayinde-v-London-Borough-of-Haringey-and-Al-Haroun-v-Qatar-National-Bank.pdf](https://www.judiciary.uk/wp-content/uploads/2025/06/Ayinde-v-London-Borough-of-Haringey-and-Al-Haroun-v-Qatar-National-Bank.pdf) |
| F-07 | 투자자문사 AI 표시 | [https://www.sec.gov/newsroom/press-releases/2024-36](https://www.sec.gov/newsroom/press-releases/2024-36) |
| D-01 | Personal Agent | [https://aifactory.space/ko/competitions/9326](https://aifactory.space/ko/competitions/9326) |
| D-02 | 영상 제작 가이드 | [https://info.devpost.com/blog/6-tips-for-making-a-hackathon-demo-video](https://info.devpost.com/blog/6-tips-for-making-a-hackathon-demo-video) |
| D-03 | 심사위원 인터뷰 | [https://info.devpost.com/blog/hackathon-judging-tips](https://info.devpost.com/blog/hackathon-judging-tips) |
| D-04 | Agent Development Kit | [https://googlecloudmultiagents.devpost.com/updates](https://googlecloudmultiagents.devpost.com/updates) |
| D-05 | Built-in AI Challenge | [https://developer.chrome.com/blog/ai-challenge-2025?hl=en](https://developer.chrome.com/blog/ai-challenge-2025?hl=en) |
| D-06 | Gemini Hackathon | [https://googlecloudgeminihackathon.devpost.com/rules](https://googlecloudgeminihackathon.devpost.com/rules) |
| A1 | AI Tinkerers SF 공식 결과 | [https://sf.aitinkerers.org/hackathons/h_tV5wkIy3tdE/showcase](https://sf.aitinkerers.org/hackathons/h_tV5wkIy3tdE/showcase) |
| A2 | ElevenLabs 수상 발표 | [https://elevenlabs.io/blog/announcing-the-winners-of-the-elevenlabs-worldwide-hackathon](https://elevenlabs.io/blog/announcing-the-winners-of-the-elevenlabs-worldwide-hackathon) |
| A3 | Claimsio 구현 | [https://devpost.com/software/claimsio](https://devpost.com/software/claimsio) |
| A4 | AI Tinkerers 녹화 가이드 | [https://vancouver.aitinkerers.org/docs/public/video_production_guide.md](https://vancouver.aitinkerers.org/docs/public/video_production_guide.md) |
| A5 | JetBrains 심사 노트 | [https://blog.jetbrains.com/ai/2026/06/how-to-win-a-hackathon-notes-from-the-judging-table/](https://blog.jetbrains.com/ai/2026/06/how-to-win-a-hackathon-notes-from-the-judging-table/) |
| A6 | Recoup 구독 회수 | [https://devpost.com/software/recoup-the-ai-agent-that-gets-your-money-back](https://devpost.com/software/recoup-the-ai-agent-that-gets-your-money-back) |
| A7 | Recoup 복지 상담 | [https://devpost.com/software/recoup-x6jnbc](https://devpost.com/software/recoup-x6jnbc) |
| A8 | Plainletter 프로젝트 | [https://devpost.com/software/plainletter](https://devpost.com/software/plainletter) |
| A9 | OneDecision 시연 설명 | [https://devpost.com/software/onedecision](https://devpost.com/software/onedecision) |
| A10 | Plainletter README | [https://github.com/voyagi/plainletter/tree/583928974df4d0b9158195cefd55a1d4256ea25f](https://github.com/voyagi/plainletter/tree/583928974df4d0b9158195cefd55a1d4256ea25f) |
| B1 | 할부거래법 제2조 | [https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1020469289](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1020469289) |
| B2 | 할부거래법 제16조 | [https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1020469077](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1020469077) |
| B3 | 할부거래법 시행령 제11조 | [https://www.law.go.kr/LSW/lsSideInfoP.do?docCls=jo&joBrNo=00&joNo=0011&lsiSeq=287001&urlMode=lsScJoRltInfoR](https://www.law.go.kr/LSW/lsSideInfoP.do?docCls=jo&joBrNo=00&joNo=0011&lsiSeq=287001&urlMode=lsScJoRltInfoR) |
| B4 | 법률 검색 평가 원논문 | [https://dho.stanford.edu/wp-content/uploads/Legal_RAG_Hallucinations.pdf](https://dho.stanford.edu/wp-content/uploads/Legal_RAG_Hallucinations.pdf) |
| B5 | LangSmith 평가 유형 | [https://docs.langchain.com/langsmith/evaluation-types](https://docs.langchain.com/langsmith/evaluation-types) |
| G1 | PM 기대값 #18 | [https://github.com/KANT-2/langsmith-kch/blob/e78a8dd2ac8a9b852979b00384276601abaa104d/docs/pm/expected_cases_v1_4.json](https://github.com/KANT-2/langsmith-kch/blob/e78a8dd2ac8a9b852979b00384276601abaa104d/docs/pm/expected_cases_v1_4.json) |
| G2 | 통합 PR #33 | [https://github.com/KANT-2/langsmith-kch/pull/33](https://github.com/KANT-2/langsmith-kch/pull/33) |
| G3 | 개인화 PR #20 | [https://github.com/KANT-2/langsmith-kch/pull/20](https://github.com/KANT-2/langsmith-kch/pull/20) |
| G4 | main 공지 API | [https://github.com/KANT-2/langsmith-kch/blob/6676459e104d059534a8968cb1f5de38e850a30e/backend/app/api/notices.py](https://github.com/KANT-2/langsmith-kch/blob/6676459e104d059534a8968cb1f5de38e850a30e/backend/app/api/notices.py) |
| G5 | 요청서 PR #15 | [https://github.com/KANT-2/langsmith-kch/pull/15](https://github.com/KANT-2/langsmith-kch/pull/15) |
| G6 | 화면 PR #22 | [https://github.com/KANT-2/langsmith-kch/pull/22](https://github.com/KANT-2/langsmith-kch/pull/22) |
| G7 | 과거 실행 집계 | [https://github.com/KANT-2/langsmith-kch/blob/e78a8dd2ac8a9b852979b00384276601abaa104d/docs/pm/FINAL_HANDOFF_1217.md](https://github.com/KANT-2/langsmith-kch/blob/e78a8dd2ac8a9b852979b00384276601abaa104d/docs/pm/FINAL_HANDOFF_1217.md) |
| G8 | 평가 데이터 PR #35 | [https://github.com/KANT-2/langsmith-kch/pull/35](https://github.com/KANT-2/langsmith-kch/pull/35) |