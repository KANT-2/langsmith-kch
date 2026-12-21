"""능동 실행 스케줄러 (Wave 2 / 03). 담당: 테크 리드.

- tick.py    모든 활성 세션을 돌며 ① 차용 기한 점검 ② 이용권·공지 능동 스캔 + 이벤트 영속화
             (docs kind `events`) ③ EventKind → Case/Notification 라우터
             (app/notifications/store.py)
- router.py  EventKind별 알림 라우팅 (같은 event는 멱등: 알림 중복 0건)
- runner.py  단일 실행 보장(프로세스 lock + Postgres advisory lock) · POST /api/internal/tick ·
             SCHEDULER_ENABLED일 때 asyncio 백그라운드 루프
"""
