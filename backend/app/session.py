"""게스트 세션. 서버가 만든 세션 ID만 믿는다 (쿠키 값을 사용자 ID로 그대로 쓰지 않음).

팀 브랜치 feat/tech-session-isolation의 app/session.py를 옮겨 왔다. 바깥 모양은 같다:
쿠키 이름 kch_session, POST/DELETE /api/session, app.state.sessions.get(session_id) → 없으면 None.
다른 점: 세션마다 승인 저장소(InMemoryStore)를 두지 않는다 (그 저장소는 이 브랜치에 없음).
대신 세션이 끝날 때(삭제·만료) 알림을 받을 함수를 등록할 수 있다 → 환불 원장도 함께 지운다.
팀 브랜치를 합칠 때는 그쪽 파일을 쓰고 add_drop_listener만 옮기면 된다.

- 세션 ID는 secrets.token_urlsafe(32). HttpOnly 쿠키로만 주고받는다
- owner_id는 세션 ID 자체가 아니라 그 해시(owner_for). 기록·응답·추적에 세션 ID가 남지 않는다
- 상한에 닿아도 쓰고 있는 세션을 밀어내지 않는다. 만료된 것만 정리하고, 그래도 꽉 차면 503
- 만들고 한 번도 안 쓴 세션은 짧게(fresh_ttl_s) 둔다. 같은 IP에서 너무 자주 만들면 429
- 서버를 다시 켜면 사라진다
"""

import hashlib
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

COOKIE = "kch_session"


def owner_for(session_id: str) -> str:
    """세션 ID → owner_id. 되돌릴 수 없으므로 owner_id가 노출돼도 세션을 가로챌 수 없다."""
    return "guest-" + hashlib.sha256(session_id.encode()).hexdigest()[:24]


class CapacityFull(Exception):
    """세션 자리가 없음 → 503. 기존 세션은 건드리지 않는다."""


@dataclass
class GuestSession:
    owner_id: str
    last_seen: float
    used: bool = False  # 만든 뒤 한 번이라도 썼는지


class SessionRegistry:
    def __init__(
        self,
        ttl_s: float,
        max_sessions: int,
        fresh_ttl_s: float = 600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_s = ttl_s
        self.fresh_ttl_s = min(fresh_ttl_s, ttl_s)
        self.max_sessions = max_sessions
        self.clock = clock
        self.lock = threading.Lock()
        self._sessions: dict[str, GuestSession] = {}
        self._drop_listeners: list[Callable[[str], None]] = []

    def __len__(self) -> int:
        return len(self._sessions)

    def add_drop_listener(self, fn: Callable[[str], None]) -> None:
        """세션이 삭제·만료되면 fn(owner_id)을 부른다 (lock 밖에서)."""
        self._drop_listeners.append(fn)

    def create(self) -> tuple[str, GuestSession]:
        with self.lock:
            dead = self._expire()
            if len(self._sessions) >= self.max_sessions:
                full = True
            else:
                full = False
                session_id = secrets.token_urlsafe(32)
                entry = GuestSession(owner_for(session_id), self.clock())
                self._sessions[session_id] = entry
        self._notify(dead)
        if full:
            raise CapacityFull
        return session_id, entry

    def get(self, session_id: str | None) -> GuestSession | None:
        """있고 만료 전이면 세션을 돌려주고 사용 시각을 갱신한다."""
        if not session_id:
            return None
        with self.lock:
            dead = self._expire()
            entry = self._sessions.get(session_id)
            if entry is not None:
                entry.last_seen, entry.used = self.clock(), True
        self._notify(dead)
        return entry

    def drop(self, session_id: str | None) -> bool:
        with self.lock:
            entry = self._sessions.pop(session_id or "", None)
        if entry is None:
            return False
        self._notify([entry.owner_id])
        return True

    def _expire(self) -> list[str]:
        now = self.clock()
        dead = [
            sid
            for sid, e in self._sessions.items()
            if now - e.last_seen >= (self.ttl_s if e.used else self.fresh_ttl_s)
        ]
        return [self._sessions.pop(sid).owner_id for sid in dead]

    def _notify(self, owners: list[str]) -> None:
        for owner in owners:
            for fn in self._drop_listeners:
                fn(owner)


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
