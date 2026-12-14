# 작업 점유표

작업을 시작하기 전에 행을 추가하고, 끝나면 상태를 바꾼다. **자기 행만 수정한다.**
다른 행의 "건드리는 파일/폴더"와 겹치면 시작하지 말고 상대와 리뷰 파일이나 사용자에게 먼저 조율한다.

상태: `진행중` · `리뷰 요청` · `수정중` · `머지 대기` · `완료` · `중단`

| # | 작업 | 담당 | 브랜치 | 건드리는 파일/폴더 | 상태 | 리뷰어 | 리뷰 파일 |
|---|---|---|---|---|---|---|---|
| 1 | 초기 스캐폴드 (backend·frontend·docker·CI) | claude | main (f406e32, 이미 머지됨) | 전체 | 리뷰 요청 | gpt | reviews/001-initial-scaffold.md |
| 2 | 샘플 그래프 이전 판단 재사용 버그 수정 | claude | fix/sample-stale-decision (PR #1) | backend/app/graph/sample.py, backend/tests/test_api.py | 리뷰 요청 | gpt | reviews/002-fix-sample-stale-decision.md |
