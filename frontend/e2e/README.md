# U05 선결제 브라우저 통합 검사

로컬 전용이다. 매번 새 브라우저 컨텍스트를 만들며 세션 만료 검사에서 해당 테스트 세션을 삭제한다. 외부 발송은 없다.

## 재현 환경

- 화면은 #22 8d260b7 기반의 이 변경본, 서버는 #33 fc59ff0 기반 416ecf2를 사용했다. main 단독 검사가 아니다.
- #35 e99b232의 data/fixtures/pass_user_{a,b,c,d}.json 네 개를 빈 임시 디렉터리에 복사한다. data/fixtures/scenarios/pass_user_a_s04_missing_sessions.json을 같은 디렉터리에 pass_user_x.json으로 복사하고 pass_id를 pass-x, member.display_name을 사용자 X로 바꾼다. A와 같은 ID를 쓰면 한쪽 데이터가 가려진다.
- backend에서 uv sync --frozen 후 FIXTURES_DIR에 위 디렉터리의 절대 경로를 지정한다. OPENAI_API_KEY 없이 LANGSMITH_TRACING=false, ALLOW_INCOMPLETE_APPROVAL=false, STUB_STEP_DELAY_S=0.1, SESSION_CREATE_LIMIT=120, CORS_ORIGINS='["http://127.0.0.1:13106"]' 환경으로 실행한다.
- frontend에서 NEXT_PUBLIC_API_URL=http://127.0.0.1:18106 으로 설정한다. Playwright는 별도 설치하고 브라우저 실행 파일이 이미 있다면 CHROMIUM 환경변수로 경로를 지정할 수 있다.

각 서버를 별도 터미널에서 실행한다.

```sh
# backend
uv run --frozen uvicorn app.main:app --host 127.0.0.1 --port 18106
# frontend
npm ci --legacy-peer-deps
npm run dev -- --hostname 127.0.0.1 --port 13106
# frontend의 별도 터미널에서 실행
npm install --no-save --package-lock=false --legacy-peer-deps playwright
npx playwright install chromium
node e2e/u05.mjs
```

## 관찰 결과

Chromium 390×844 및 1360×900에서 Next.js 화면을 조작하고 같은 세션의 API로 결과를 대조했다. U05_SHOTS를 지정하면 해당 폴더에 스크린샷을 저장한다.

| 조건 | 확인한 결과 |
|---|---|
| S05 A | 192만 원과 160만 원 별도 표시. 카드사와 업체 초안에 인용 각 2개, 전체 고유 4개 |
| S05 B, C, D | B와 C는 업체만, D는 잔여 0회로 SILENT |
| S04 X | 이용 횟수 누락으로 HOLD, 요청서와 발송 0건 |
| 버전 및 이용권 | 다른 이용권 정정 404, 수정 전 탭의 승인 409, 새 본문 표시, 발송 0건 |
| S06 | 편집 후 승인 전 0건, 두 탭에서 같은 버전 승인 후 모의 발송함 1건 |
| S07 | 거절 뒤 중복 공지 SILENT, 발송 0건 |
| S03 | 승계 ACTION과 폐업 철회 HOLD 모두 옛 승인 409, 다른 대기 요청서까지 버튼 잠금, 최신 사건 이동, 발송 0건 |
| 세션과 진행 상태 | 다른 세션 조회 404, 세션 삭제 뒤 승인 시 만료 화면, 최종 실행에서 SSE 연결 10개에서 HTTP 200 관찰 |

실행 예시는 A case-87c520246d, 승계 case-313731a5eb, 철회 case-911139cbf0이다. 서버 재시작 시 사라지는 로컬 사건 ID다. 실모델 성능, LangSmith 추적, 배포 환경 재현은 별도 검증이 필요하다.
