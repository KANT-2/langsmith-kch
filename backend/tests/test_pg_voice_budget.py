"""음성 호출량 제한의 Postgres 동시성 (TEST_DATABASE_URL이 있을 때만).

- 같은 세션에 동시에 들어온 여러 워커(PgStore) 호출이 한 시간 한도를 넘지 않는다
- 워커가 재시작해도 같은 시간 창의 사용량이 이어지고, 한 시간이 지나면 새 창이 시작된다
"""

import threading
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.api import voice as voice_api
from tests.test_pg_store import restart

KST = ZoneInfo("Asia/Seoul")
START = datetime(2026, 12, 21, 10, 0, tzinfo=KST)


def test_concurrent_voice_calls_across_workers_never_exceed_limit(new_pg_store):
    limit = 5
    settings = SimpleNamespace(voice_max_requests_per_hour=limit)
    stores = [new_pg_store("s-voice") for _ in range(12)]
    barrier = threading.Barrier(len(stores))
    results: list[int | None] = []
    errors: list[Exception] = []
    lock = threading.Lock()

    def go(store):
        try:
            barrier.wait()
            blocked = voice_api._take_voice_budget(store, settings, START)
            code = 0 if blocked is None else blocked.status_code
            with lock:
                results.append(code)
        except Exception as e:  # pragma: no cover - 실패 보고용
            errors.append(e)

    threads = [threading.Thread(target=go, args=(s,)) for s in stores]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    assert results.count(0) == limit, results
    assert results.count(429) == len(stores) - limit, results
    # 문서 하나(세션 시간 창)에 정확히 한도만큼 기록됐다
    hit = stores[0].get_doc(voice_api.KIND_VOICE_USAGE, voice_api.DOC_VOICE_USAGE)
    assert hit is not None and hit[1]["requests"] == limit


def test_voice_budget_window_survives_restart_and_resets_after_an_hour(new_pg_store):
    settings = SimpleNamespace(voice_max_requests_per_hour=1)
    store = new_pg_store("s-voice-restart")
    assert voice_api._take_voice_budget(store, settings, START) is None
    # 재시작 뒤 같은 시간 창: 한도 소진 상태가 이어진다
    restarted = restart(store)
    blocked = voice_api._take_voice_budget(restarted, settings, START + timedelta(minutes=30))
    assert blocked is not None and blocked.status_code == 429
    # 한 시간이 지나면 새 창
    assert (
        voice_api._take_voice_budget(restarted, settings, START + timedelta(hours=1, seconds=1))
        is None
    )
