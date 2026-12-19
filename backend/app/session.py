"""게스트 세션별 저장소. 다른 사람의 이용권·사건·요청서·발송함이 섞이지 않게 한다 (점유표 #8).

- 세션 ID는 서버가 만들고 HttpOnly 쿠키로만 주고받는다 (화면 코드가 읽거나 바꿀 수 없음)
- 쿠키인 이유: SSE(EventSource)는 헤더를 붙일 수 없지만 쿠키는 보낸다
- 세션마다 InMemoryStore를 하나씩 두고, 만들 때 예제 이용권(fixtures)을 넣는다
- 세션 ID는 나중에 PersonalProfile·EventEnvelope의 owner_id가 된다
- DATABASE_URL이 없으면 서버를 다시 켜면 사라진다. 있으면 Postgres에 남는다 (PgSessionRegistry)

남의 세션을 지우지 않는다 (리뷰 006)
- 상한에 닿아도 쓰고 있는 세션을 밀어내지 않는다. 만료된 것만 정리하고,
  그래도 꽉 차면 새 세션을 거절(503)
- 만들고 한 번도 안 쓴 세션은 짧게(fresh_ttl_s) 두어, 반복 생성으로 자리를 오래 차지하지 못하게 한다
- 같은 곳(IP)에서 짧은 시간에 너무 많이 만들면 429 (SessionCreateLimiter)
- 세션을 지우면 저장소를 닫는다(closed). 진행 중인 파이프라인과 SSE는 다음 단계에서 멈춘다

다른 기능의 사용자별 데이터 (S17 환불 후속 추적)
- owner_id = owner_for(세션 ID). 세션 ID의 해시라 기록·응답에 세션 ID가 남지 않는다
- 세션이 삭제·만료되면 add_drop_listener로 등록한 함수를 owner_id로 부른다 (lock 밖에서)
"""

import hashlib
import logging
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.approval.pg_store import Heartbeat, PgStore, init_db, open_pool
from app.approval.store import InMemoryStore

if TYPE_CHECKING:
    from psycopg_pool import ConnectionPool

    from app.config import Settings

COOKIE = "kch_session"
log = logging.getLogger(__name__)


def owner_for(session_id: str) -> str:
    """세션 ID → owner_id. 되돌릴 수 없으므로 owner_id가 노출돼도 세션을 가로챌 수 없다."""
    return "guest-" + hashlib.sha256(session_id.encode()).hexdigest()[:24]


class CapacityFull(Exception):
    """세션 자리가 없음 → 503. 기존 세션은 건드리지 않는다."""


@dataclass
class _Entry:
    store: InMemoryStore
    last_seen: float
    used: bool = False  # 만든 뒤 한 번이라도 썼는지


class SessionRegistry:
    def __init__(
        self,
        fixtures_dir: Path,
        ttl_s: float,
        max_sessions: int,
        fresh_ttl_s: float = 600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.fixtures_dir = fixtures_dir
        self.ttl_s = ttl_s
        self.fresh_ttl_s = min(fresh_ttl_s, ttl_s)
        self.max_sessions = max_sessions
        self.clock = clock
        self.lock = threading.Lock()
        self._sessions: dict[str, _Entry] = {}
        self._drop_listeners: list[Callable[[str], None]] = []

    def add_drop_listener(self, fn: Callable[[str], None]) -> None:
        """세션이 삭제·만료되면 fn(owner_id)을 부른다 (lock 밖에서)."""
        self._drop_listeners.append(fn)

    def _notify(self, session_ids: list[str]) -> None:
        for sid in session_ids:
            for fn in self._drop_listeners:
                fn(owner_for(sid))

    def __len__(self) -> int:
        return len(self._sessions)

    def create(self) -> tuple[str, InMemoryStore]:
        with self.lock:
            dead = self._expire()
            full = len(self._sessions) >= self.max_sessions
            if not full:
                session_id = secrets.token_urlsafe(32)
                store = InMemoryStore()
                self._sessions[session_id] = _Entry(store, self.clock())
        self._notify(dead)
        if full:
            raise CapacityFull
        store.load_passes(self.fixtures_dir)
        return session_id, store

    def get(self, session_id: str | None) -> InMemoryStore | None:
        """있고 만료 전이면 저장소를 돌려주고 사용 시각을 갱신한다."""
        if not session_id:
            return None
        with self.lock:
            dead = self._expire()
            entry = self._sessions.get(session_id)
            if entry is not None:
                entry.last_seen, entry.used = self.clock(), True
        self._notify(dead)
        return None if entry is None else entry.store

    def drop(self, session_id: str | None) -> bool:
        with self.lock:
            entry = self._sessions.pop(session_id or "", None)
        if entry is None:
            return False
        entry.store.close()
        self._notify([session_id])
        return True

    def _expire(self) -> list[str]:
        """만료된 세션을 지우고 그 ID들을 돌려준다 (알림은 호출자가 lock 밖에서)."""
        now = self.clock()
        dead = [
            sid
            for sid, e in self._sessions.items()
            if now - e.last_seen >= (self.ttl_s if e.used else self.fresh_ttl_s)
        ]
        for sid in dead:
            self._sessions.pop(sid).store.close()
        return dead


class PgSessionRegistry:
    """SessionRegistry와 같은 규칙을 Postgres sessions 테이블로 (DATABASE_URL이 있을 때).

    - 서버를 다시 켜도 쿠키의 세션 ID로 같은 데이터를 이어 쓴다
    - 시각은 벽시계(time.time)로 저장한다 (monotonic은 재시작하면 0부터라 못 씀)
    - 세션을 지우거나 만료되면 그 세션의 행을 모두 지운다 (ON DELETE CASCADE)
    - PgStore 객체는 이 프로세스에 캐시한다 (진행 이벤트·lock이 객체에 있음)
    """

    def __init__(
        self,
        pool: "ConnectionPool",
        fixtures_dir: Path,
        ttl_s: float,
        max_sessions: int,
        fresh_ttl_s: float = 600,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.pool = pool
        self.fixtures_dir = fixtures_dir
        self.ttl_s = ttl_s
        self.fresh_ttl_s = min(fresh_ttl_s, ttl_s)
        self.max_sessions = max_sessions
        self.clock = clock
        self.lock = threading.Lock()
        self._stores: dict[str, PgStore] = {}

    def __len__(self) -> int:
        with self.pool.connection() as conn:
            row = conn.execute("SELECT count(*) FROM sessions").fetchone()
        return int(row[0]) if row else 0

    def create(self) -> tuple[str, "PgStore"]:
        with self.lock:
            self._expire()
            if len(self) >= self.max_sessions:
                raise CapacityFull
            session_id = secrets.token_urlsafe(32)
            t = self.clock()
            with self.pool.connection() as conn:
                conn.execute(
                    "INSERT INTO sessions (session_id, created_at, last_seen) VALUES (%s, %s, %s)",
                    (session_id, t, t),
                )
            store = self._stores[session_id] = PgStore(self.pool, session_id)
        store.load_passes(self.fixtures_dir)
        return session_id, store

    def get(self, session_id: str | None) -> "PgStore | None":
        """있고 만료 전이면 저장소를 돌려주고 사용 시각을 갱신한다."""
        if not session_id:
            return None
        t = self.clock()
        with self.pool.connection() as conn:
            row = conn.execute(
                "UPDATE sessions SET last_seen = %s, used = true WHERE session_id = %s"
                " AND %s - last_seen < CASE WHEN used THEN %s ELSE %s END RETURNING session_id",
                (t, session_id, t, self.ttl_s, self.fresh_ttl_s),
            ).fetchone()
        with self.lock:
            if row is None:
                self._expire()
                if (gone := self._stores.pop(session_id, None)) is not None:
                    gone.close()
                return None
            store = self._stores.get(session_id)
            if store is None:  # 재시작 뒤 첫 요청, 또는 다른 프로세스가 만든 세션
                store = self._stores[session_id] = PgStore(self.pool, session_id)
            return store

    def drop(self, session_id: str | None) -> bool:
        with self.lock:
            with self.pool.connection() as conn:
                row = conn.execute(
                    "DELETE FROM sessions WHERE session_id = %s RETURNING session_id",
                    (session_id or "",),
                ).fetchone()
            store = self._stores.pop(session_id or "", None)
        if store is not None:
            store.close()
        return row is not None

    def _expire(self) -> None:
        """lock 안에서 호출. 만료된 세션의 행을 지우고 캐시한 저장소를 닫는다."""
        t = self.clock()
        with self.pool.connection() as conn:
            rows = conn.execute(
                "DELETE FROM sessions WHERE %s - last_seen >= CASE WHEN used THEN %s ELSE %s END"
                " RETURNING session_id",
                (t, self.ttl_s, self.fresh_ttl_s),
            ).fetchall()
        for (sid,) in rows:
            if (store := self._stores.pop(sid, None)) is not None:
                store.close()


def make_registry(settings: "Settings") -> SessionRegistry | PgSessionRegistry:
    """DATABASE_URL이 있으면 Postgres(재시작해도 남음), 없으면 메모리 (테스트·키 없는 시연)."""
    kw = {
        "fixtures_dir": settings.fixtures_dir,
        "ttl_s": settings.session_ttl_s,
        "max_sessions": settings.max_sessions,
        "fresh_ttl_s": settings.session_fresh_ttl_s,
    }
    if not settings.database_url:
        return SessionRegistry(**kw)
    pool = open_pool(settings.database_url)
    if cleaned := init_db(pool):
        log.warning("멈춘 워커가 남긴 처리 중 사건 %d건을 오류로 정리했습니다", cleaned)
    Heartbeat(pool).start()  # 살아 있다는 표시 + 죽은 워커 작업 정리 (겹친 워커는 건드리지 않음)
    return PgSessionRegistry(pool, **kw)


class SessionCreateLimiter:
    """같은 곳(IP)에서 window_s 동안 limit개까지만 세션을 만든다. 넘으면 429."""

    def __init__(
        self, limit: int, window_s: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit, self.window_s, self.clock = limit, window_s, clock
        self.lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def allow(self, client: str) -> bool:
        now = self.clock()
        with self.lock:
            for key in [k for k, q in self._hits.items() if q and now - q[-1] >= self.window_s]:
                del self._hits[key]  # 오래된 기록 정리 (메모리 상한)
            q = self._hits.setdefault(client, deque())
            while q and now - q[0] >= self.window_s:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True
