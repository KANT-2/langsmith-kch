# 발표 전 배포 반영 메모 (12/23)

## 1. 시연 데이터 바꾸기
- 배포 백엔드 환경변수 `FIXTURES_DIR=/app/data/demo` (render.yaml, deploy/aws/compose.yml, backend/Dockerfile은 이 브랜치에서 이미 바꿨어요)
- 동네 양도글 데모 데이터도 `data/demo/listings/transfer_listings.json`에 있어요.

## 2. 떼돈 목소리(서버 TTS)가 안 나오는 원인 — 12/22 밤 직접 확인
- 증상: 배포 사이트와 로컬 모두 `/api/voice/preview`가 `502 tts_failed`
- 원인: OpenAI가 `403`으로 거절해요. **지금 키가 속한 OpenAI 프로젝트에 음성 모델 권한이 없어요.**
  - gpt-4o-mini-tts → 403 "does not have access to model"
  - tts-1, tts-1-hd → 403 (같은 이유)
- 해결: OpenAI 대시보드 → 해당 Project → Limits(모델 사용 허용 목록)에서 `gpt-4o-mini-tts` 허용. 또는 음성 권한이 있는 프로젝트의 키를 쓰기. **코드 수정은 필요 없어요.**
- 그동안: 대화 화면 소리 버튼과 설정의 미리 듣기 모두 이 기기 목소리로 대신 읽어요.

## 3. 병합 순서
1. PR(feat/kant-final-1223) 리뷰 → main 병합 (PM)
2. Vercel 프론트 재배포, 백엔드 재배포 + 위 환경변수
3. 배포 사이트에서 확인: 내 약속 8곳 / 달력 / 동네 양도 / 이자 선택 / 미리 듣기
