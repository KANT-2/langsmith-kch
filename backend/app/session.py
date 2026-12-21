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
"""

import logging
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from psycopg.types.json import Jsonb

from app.approval.pg_store import (
    Heartbeat,
    PgStore,
    init_db,
    merge_sessions,
    open_pool,
)
from app.approval.store import InMemoryStore
from app.auth.models import OAuthIdentity, User

if TYPE_CHECKING:
    from psycopg_pool import ConnectionPool

    from app.config import Settings

COOKIE = "kch_session"
log = logging.getLogger(__name__)


class CapacityFull(Exception):
    """세션 자리가 없음 → 503. 기존 세션은 건드리지 않는다."""


@dataclass
class _Entry:
    store: InMemoryStore
    last_seen: float
    used: bool = False  # 만든 뒤 한 번이라도 썼는지
    user_id: str | None = None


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
        self.lock = threading.RLock()
        self._sessions: dict[str, _Entry] = {}
        self._users: dict[str, User] = {}
        self._oauth: dict[tuple[str, str], str] = {}
        self._user_sessions: dict[str, str] = {}

    def __len__(self) -> int:
        return len(self._sessions)

    def create(self) -> tuple[str, InMemoryStore]:
        with self.lock:
            self._expire()
            if len(self._sessions) >= self.max_sessions:
                raise CapacityFull
            session_id = secrets.token_urlsafe(32)
            store = InMemoryStore()
            self._sessions[session_id] = _Entry(store, self.clock())
        store.load_passes(self.fixtures_dir)
        return session_id, store

    def get(self, session_id: str | None) -> InMemoryStore | None:
        """있고 만료 전이면 저장소를 돌려주고 사용 시각을 갱신한다."""
        if not session_id:
            return None
        with self.lock:
            self._expire()
            entry = self._sessions.get(session_id)
            if entry is None:
                return None
            entry.last_seen, entry.used = self.clock(), True
            return entry.store

    def drop(self, session_id: str | None) -> bool:
        with self.lock:
            entry = self._sessions.pop(session_id or "", None)
            if entry is not None and entry.user_id:
                if self._user_sessions.get(entry.user_id) == session_id:
                    self._user_sessions.pop(entry.user_id, None)
        if entry is None:
            return False
        entry.store.close()
        return True

    def list_stores(self) -> list[tuple[str, InMemoryStore]]:
        """스케줄러 tick용: 지금 살아 있는 세션의 (session_id, 저장소) 목록."""
        with self.lock:
            self._expire()
            return [(sid, e.store) for sid, e in self._sessions.items() if not e.store.closed]

    def _expire(self) -> None:
        now = self.clock()
        dead = [
            sid
            for sid, e in self._sessions.items()
            if e.user_id is None
            and now - e.last_seen >= (self.ttl_s if e.used else self.fresh_ttl_s)
        ]
        for sid in dead:
            self._sessions.pop(sid).store.close()

    # --- 계정 (OAuth 로그인) ---
    def user_for_session(self, session_id: str | None) -> User | None:
        if not session_id:
            return None
        with self.lock:
            entry = self._sessions.get(session_id)
            if entry is None or not entry.user_id:
                return None
            return self._users.get(entry.user_id)

    def _user_for_identity_locked(self, identity: OAuthIdentity) -> User:
        key = (identity.provider, identity.subject)
        at = datetime.now(UTC)
        uid = self._oauth.get(key)
        cur = self._users.get(uid) if uid else None
        if cur is None and identity.email:
            # 같은 provider·이메일로 이미 만든 계정이 있으면 새 계정을 만들지 않고 잇는다
            for u in self._users.values():
                if u.provider == identity.provider and u.email == identity.email:
                    cur = u
                    break
        if cur is None:
            uid = f"usr-{secrets.token_hex(6)}"
            user = User(
                user_id=uid,
                email=identity.email,
                name=identity.name,
                provider=identity.provider,
                created_at=at,
                updated_at=at,
            )
        else:
            uid = cur.user_id
            user = cur.model_copy(
                update={
                    "email": identity.email or cur.email,
                    "name": identity.name or cur.name,
                    "updated_at": at,
                }
            )
        self._users[uid] = user
        self._oauth[key] = uid
        return user

    def login_with_oauth(self, session_id: str | None, identity: OAuthIdentity) -> tuple[User, str]:
        """OAuth 신원을 계정에 연결하고, 이 사용자의 기준 세션 ID를 돌려준다.

        - 첫 로그인: 지금 게스트 세션을 그대로 사용자 세션으로 묶는다 (만든 데이터 승계)
        - 다시 로그인: 새 게스트 세션의 데이터를 기존 사용자 세션으로 합치고 기준 세션을 돌려준다
        - 다른 사용자 세션이면 그 데이터를 섞지 않고 새 세션을 받아 그 계정에 묶는다
        """
        with self.lock:
            self._expire()
            user = self._user_for_identity_locked(identity)
            cur = self._sessions.get(session_id or "")
            own_sid = session_id or ""
            if cur is None or (cur.user_id is not None and cur.user_id != user.user_id):
                own_sid, _ = self.create()
                cur = self._sessions[own_sid]
            existing_sid = self._user_sessions.get(user.user_id)
            existing = self._sessions.get(existing_sid) if existing_sid else None
            if (
                existing is not None
                and existing.user_id == user.user_id
                and own_sid != existing_sid
            ):
                cur.store.merge_into(existing.store)
                self._sessions.pop(own_sid, None)
                cur.store.close()
                existing.last_seen, existing.used = self.clock(), True
                return user, existing_sid
            cur.user_id = user.user_id
            cur.last_seen, cur.used = self.clock(), True
            self._user_sessions[user.user_id] = own_sid
            return user, own_sid

    def logout(self, session_id: str | None) -> bool:
        """로그아웃. 게스트 세션은 지우고, 사용자 세션은 계정 데이터를 남긴 채 쿠키만 끊는다."""
        if not session_id:
            return False
        with self.lock:
            entry = self._sessions.get(session_id)
            if entry is None:
                return False
            if entry.user_id is not None:
                entry.last_seen = self.clock()
                return True
            self._sessions.pop(session_id, None)
        entry.store.close()
        return True

    def account_counts(self) -> tuple[int, int]:
        """(users, oauth_accounts) — 진단·테스트용."""
        with self.lock:
            return len(self._users), len(self._oauth)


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
        self.lock = threading.RLock()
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
        """lock 안에서 호출. 만료된 게스트 세션의 행을 지우고 캐시한 저장소를 닫는다."""
        t = self.clock()
        with self.pool.connection() as conn:
            rows = conn.execute(
                "DELETE FROM sessions WHERE user_id IS NULL"
                " AND %s - last_seen >= CASE WHEN used THEN %s ELSE %s END"
                " RETURNING session_id",
                (t, self.ttl_s, self.fresh_ttl_s),
            ).fetchall()
        for (sid,) in rows:
            if (store := self._stores.pop(sid, None)) is not None:
                store.close()

    def list_stores(self) -> list[tuple[str, "PgStore"]]:
        """스케줄러 tick용: Postgres에 남아 있는 세션의 (session_id, 저장소) 목록."""
        with self.pool.connection() as conn:
            rows = conn.execute("SELECT session_id FROM sessions ORDER BY created_at").fetchall()
        out: list[tuple[str, PgStore]] = []
        with self.lock:
            for (sid,) in rows:
                store = self._stores.get(sid)
                if store is None:
                    store = self._stores[sid] = PgStore(self.pool, sid)
                if not store.closed:
                    out.append((sid, store))
        return out

    # --- 계정 (OAuth 로그인) ---
    @staticmethod
    def _row_user(row: tuple) -> User:
        return User.model_validate(
            {
                "user_id": row[0],
                "email": row[1],
                "name": row[2],
                "provider": row[3],
                "created_at": row[4],
                "updated_at": row[5],
            }
        )

    def user_for_session(self, session_id: str | None) -> User | None:
        if not session_id:
            return None
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT u.user_id, u.email, u.name, u.provider, u.created_at, u.updated_at"
                " FROM sessions s JOIN users u ON u.user_id = s.user_id"
                " WHERE s.session_id = %s",
                (session_id,),
            ).fetchone()
        return self._row_user(row) if row else None

    def login_with_oauth(self, session_id: str | None, identity: OAuthIdentity) -> tuple[User, str]:
        """OAuth 신원으로 계정을 찾거나 만들고 이 사용자의 기준 세션을 돌려준다."""
        with self.lock:
            self._expire()
            at = datetime.now(UTC)
            with self.pool.connection() as conn:
                row = conn.execute(
                    "SELECT u.user_id, u.email, u.name, u.provider, u.created_at, u.updated_at"
                    " FROM oauth_accounts a JOIN users u ON u.user_id = a.user_id"
                    " WHERE a.provider = %s AND a.subject = %s",
                    (identity.provider, identity.subject),
                ).fetchone()
                if row is None and identity.email:
                    row = conn.execute(
                        "SELECT user_id, email, name, provider, created_at, updated_at FROM users"
                        " WHERE provider = %s AND email = %s LIMIT 1",
                        (identity.provider, identity.email),
                    ).fetchone()
                if row is None:
                    uid = f"usr-{secrets.token_hex(6)}"
                    body = {
                        "email": identity.email,
                        "name": identity.name,
                        "provider": identity.provider,
                    }
                    conn.execute(
                        "INSERT INTO users (user_id, email, name, provider, created_at,"
                        " updated_at, body) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (
                            uid,
                            identity.email,
                            identity.name,
                            identity.provider,
                            at,
                            at,
                            Jsonb(body),
                        ),
                    )
                    row = (uid, identity.email, identity.name, identity.provider, at, at)
                else:
                    uid = row[0]
                    conn.execute(
                        "UPDATE users SET email = COALESCE(%s, email), name = COALESCE(%s, name),"
                        " updated_at = %s WHERE user_id = %s",
                        (identity.email, identity.name, at, uid),
                    )
                conn.execute(
                    "INSERT INTO oauth_accounts (provider, subject, user_id, email, created_at,"
                    " updated_at, body) VALUES (%s, %s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (provider, subject) DO UPDATE SET email = EXCLUDED.email,"
                    " updated_at = EXCLUDED.updated_at, body = EXCLUDED.body",
                    (
                        identity.provider,
                        identity.subject,
                        uid,
                        identity.email,
                        at,
                        at,
                        Jsonb(
                            {
                                "subject": identity.subject,
                                "email": identity.email,
                                "name": identity.name,
                            }
                        ),
                    ),
                )
                user_row = conn.execute(
                    "SELECT user_id, email, name, provider, created_at, updated_at FROM users"
                    " WHERE user_id = %s",
                    (uid,),
                ).fetchone()
            user = self._row_user(user_row)

            t = self.clock()
            cur = None
            if session_id:
                with self.pool.connection() as conn:
                    cur = conn.execute(
                        "SELECT user_id FROM sessions WHERE session_id = %s", (session_id,)
                    ).fetchone()
            own_sid = session_id or ""
            if cur is None or (cur[0] is not None and cur[0] != user.user_id):
                own_sid, _ = self.create()
            with self.pool.connection() as conn:
                existing = conn.execute(
                    "SELECT session_id FROM sessions WHERE user_id = %s AND session_id <> %s"
                    " ORDER BY created_at LIMIT 1",
                    (user.user_id, own_sid),
                ).fetchone()
            if existing is not None:
                canonical = existing[0]
                merge_sessions(self.pool, own_sid, canonical)
                if (old := self._stores.pop(own_sid, None)) is not None:
                    old.close()
            else:
                canonical = own_sid
                with self.pool.connection() as conn:
                    conn.execute(
                        "UPDATE sessions SET user_id = %s, used = true, last_seen = %s"
                        " WHERE session_id = %s",
                        (user.user_id, t, own_sid),
                    )
            with self.pool.connection() as conn:
                conn.execute(
                    "UPDATE sessions SET used = true, last_seen = %s"
                    " WHERE session_id = %s AND user_id = %s",
                    (t, canonical, user.user_id),
                )
            return user, canonical

    def logout(self, session_id: str | None) -> bool:
        if not session_id:
            return False
        with self.lock:
            with self.pool.connection() as conn:
                row = conn.execute(
                    "SELECT user_id FROM sessions WHERE session_id = %s", (session_id,)
                ).fetchone()
                if row is None:
                    return False
                if row[0] is not None:  # 사용자 세션은 남긴다 (다음 로그인에서 이어 쓰기)
                    conn.execute(
                        "UPDATE sessions SET last_seen = %s WHERE session_id = %s",
                        (self.clock(), session_id),
                    )
                    return True
                conn.execute("DELETE FROM sessions WHERE session_id = %s", (session_id,))
            if (store := self._stores.pop(session_id, None)) is not None:
                store.close()
            return True

    def account_counts(self) -> tuple[int, int]:
        with self.pool.connection() as conn:
            u = conn.execute("SELECT count(*) FROM users").fetchone()[0]
            a = conn.execute("SELECT count(*) FROM oauth_accounts").fetchone()[0]
        return int(u), int(a)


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
