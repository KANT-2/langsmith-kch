"""공개 데이터 연동 (G02) — 국세청 사업자등록 상태조회 · 한국소비자원 피해구제 · 카카오 로컬.

원칙
- 각 API의 실제 계약(요청 파라미터·헤더·응답 모양)대로 호출하고, 응답을 검증한 뒤 정규화한다.
- 키가 없거나 아직 활용신청만 되고 URL이 없는 소스는 **연결 대기(connection_pending)** 로 표시한다.
  가짜 응답으로 "연결 완료"를 만들지 않는다. 국세청 조회만 로컬·테스트 시연용 가짜 명부가 있고,
  그 결과는 source="fake" 로 구분해 실제 조회로 표시하지 않는다.
- 호출은 출처(provenance: source_name·provider·endpoint·retrieved_at·license·attribution·cached)를
  함께 돌려주고, 세션 저장소에 호출 감사 기록(kind=`public_data_audit`)을 남긴다.
- 캐시(TTL)와 호출 제한(분당)을 공용으로 둔다. 실패·오류는 캐시하지 않는다.
"""

from .cache import CACHE, LIMITER, RateLimiter, TTLCache
from .service import (
    SOURCE_IDS,
    PublicDataError,
    consumer_disputes,
    get_status,
    kakao_local_search,
    list_audit,
    lookup_nts_status,
    reset_runtime_state,
)

__all__ = [
    "CACHE",
    "LIMITER",
    "SOURCE_IDS",
    "PublicDataError",
    "RateLimiter",
    "TTLCache",
    "consumer_disputes",
    "get_status",
    "kakao_local_search",
    "list_audit",
    "lookup_nts_status",
    "reset_runtime_state",
]
