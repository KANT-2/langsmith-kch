"""게스트 세션별 저장소. 다른 사람의 이용권·사건·요청서·발송함이 섞이지 않게 한다 (점유표 #8).

- 세션 ID는 서버가 만들고 HttpOnly 쿠키로만 주고받는다 (화면 코드가 읽거나 바꿀 수 없음)
- 쿠키인 이유: SSE(EventSource)는 헤더를 붙일 수 없지만 쿠키는 보낸다
- 세션마다 InMemoryStore를 하나씩 두고, 만들 때 예제 이용권(fixtures)을 넣는다
- 오래 안 쓴 세션은 지우고(ttl), 개수가 상한을 넘으면 가장 오래 안 쓴 것부터 지운다
- 세션 ID는 나중에 PersonalProfile·EventEnvelope의 owner_id가 된다
- 서버를 다시 켜면 사라진다 (재시작 복원은 Postgres 단계, 12/18)
"""

import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path

from app.approval.store import InMemoryStore

COOKIE = "kch_session"


class SessionRegistry:
    def __init__(
        self,
        fixtures_dir: Path,
        ttl_s: float,
        max_sessions: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.fixtures_dir = fixtures_dir
        self.ttl_s = ttl_s
        self.max_sessions = max_sessions
        self.clock = clock
        self.lock = threading.Lock()
        # session_id → (저장소, 마지막 사용 시각). 앞쪽이 가장 오래 안 쓴 세션
        self._sessions: OrderedDict[str, tuple[InMemoryStore, float]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._sessions)

    def create(self) -> tuple[str, InMemoryStore]:
        store = InMemoryStore()
        store.load_passes(self.fixtures_dir)
        session_id = secrets.token_urlsafe(32)
        with self.lock:
            self._expire()
            while len(self._sessions) >= self.max_sessions:
                self._sessions.popitem(last=False)
            self._sessions[session_id] = (store, self.clock())
        return session_id, store

    def get(self, session_id: str | None) -> InMemoryStore | None:
        """있고 만료 전이면 저장소를 돌려주고 사용 시각을 갱신한다."""
        if not session_id:
            return None
        with self.lock:
            self._expire()
            hit = self._sessions.get(session_id)
            if hit is None:
                return None
            self._sessions[session_id] = (hit[0], self.clock())
            self._sessions.move_to_end(session_id)
            return hit[0]

    def drop(self, session_id: str | None) -> bool:
        with self.lock:
            return self._sessions.pop(session_id or "", None) is not None

    def _expire(self) -> None:
        limit = self.clock() - self.ttl_s
        while self._sessions:
            sid, (_, last) = next(iter(self._sessions.items()))
            if last > limit:
                break
            del self._sessions[sid]
