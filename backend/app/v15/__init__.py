"""떼돈 v1.5 최종 고도화 — B~H 백엔드 모듈 묶음.

모든 판단·집계는 세션 저장소(store) 안의 실제 기록만 읽는다. 외부 발송·결제·유료 API 호출 없음.
새 판단 엔진을 만들지 않고 기존 엔진(prevention·ocr_guard·recovery·goal_tools·refund_check·
law_api·bizstatus·reports)을 호출·확장한다. 자세한 항목별 설명은 각 모듈 docstring 참고.
"""
