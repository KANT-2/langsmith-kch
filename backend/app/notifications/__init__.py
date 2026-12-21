"""알림 저장소 (Wave 2 / 03). 담당: 테크 리드.

- store.py  발생한 알림(EventKind → Notification)을 세션 저장소의 docs(kind=`notification`)에
  영속 저장·조회·읽음 처리한다. 읽음 상태는 기존 `notif_read` 문서를 그대로 쓴다
"""
