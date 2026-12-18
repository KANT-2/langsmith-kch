"""S17 저장소. 인터페이스(RefundRepository) + 메모리 구현.

규칙 (deadline.py 리뷰 007과 같은 약속)
- 사용자별 lock 하나. 같은 사용자의 변경은 한 줄로 선다. 다른 사용자끼리는 막지 않는다
- unit()은 원장의 작업 사본을 준다. 블록이 예외 없이 끝나야만 사본을 원장으로 바꿔 끼운다
  → 이벤트 · seen_keys · sequence · 멱등 기록 · 상태 전이가 함께 저장되거나 함께 버려진다
- 다른 사용자의 원장은 이 인터페이스로 볼 방법이 없다 (owner_id가 열쇠)

Postgres 구현은 같은 인터페이스로: unit() = 트랜잭션 + 사용자 행 SELECT ... FOR UPDATE.
"""

import copy
import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Protocol

from .models import OwnerLedger


class RefundRepository(Protocol):
    def unit(self, owner_id: str) -> AbstractContextManager[OwnerLedger]:
        """변경용. 블록이 성공하면 반영, 예외면 아무것도 남지 않는다."""
        ...

    def read(self, owner_id: str) -> OwnerLedger:
        """조회용 사본. 고쳐도 저장되지 않는다."""
        ...

    def drop(self, owner_id: str) -> None:
        """사용자의 원장을 통째로 지운다 (세션 삭제·만료). 진행 중인 변경이 끝난 뒤 지운다."""
        ...


class InMemoryRefundRepository:
    """서버를 다시 켜면 사라진다. 시연·테스트용."""

    def __init__(self) -> None:
        self._ledgers: dict[str, OwnerLedger] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock(self, owner_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(owner_id, threading.Lock())

    @contextmanager
    def unit(self, owner_id: str) -> Iterator[OwnerLedger]:
        with self._lock(owner_id):
            current = self._ledgers.get(owner_id) or OwnerLedger(owner_id=owner_id)
            work = copy.deepcopy(current)
            yield work
            self._ledgers[owner_id] = work  # 예외가 나면 여기 오지 않는다

    def read(self, owner_id: str) -> OwnerLedger:
        with self._lock(owner_id):
            return copy.deepcopy(self._ledgers.get(owner_id) or OwnerLedger(owner_id=owner_id))

    def drop(self, owner_id: str) -> None:
        # lock은 남긴다: 지우는 순간 lock을 기다리던 요청과 새 요청이 서로 다른 lock을 잡지 않게
        with self._lock(owner_id):
            self._ledgers.pop(owner_id, None)
