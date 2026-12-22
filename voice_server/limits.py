"""운영 안정 장치 — 동시 요청 제한(대기열·429/503), 요청 타임아웃, 메모리(RSS) 읽기.

- ``ConcurrencyGate``: ``asyncio.Semaphore``로 동시 추론 수를 제한한다. 대기열이 꽉 차면
  기다리지 않고 ``GateBusy``(429), 대기 시간이 넘으면 ``GateTimeout``(503).
- ``ThreadGate``: 같은 규칙을 **동기(스레드)** 핸들러용으로 쓴다(HF 무료 Gradio Space의
  ``gr.api`` 핸들러·FastAPI sync 라우트가 함께 쓰는 게이트). ``limits`` 한 곳에서 규칙을 관리한다.
- ``run_with_timeout``: CPU 추론은 스레드에서 돌리고 ``asyncio.wait_for``로 최대 시간을 건다
  (넘으면 ``RequestTimeout`` 504). 취소해도 스레드는 끝날 때까지 돌지만 응답은 바로 돌려준다.
- ``run_blocking_with_timeout``: sync 핸들러용 같은 타임아웃(작업 스레드 1개에 맡기고 기다린다).
- ``rss_mb``/``peak_rss_mb``: /health/ready가 현재 메모리를 정직하게 보여 준다.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import resource
import sys
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

from .errors import GateBusy, GateTimeout, RequestTimeout


class ConcurrencyGate:
    """동시 추론 수와 대기열을 제한하는 비동기 게이트."""

    def __init__(self, max_concurrency: int = 1, max_queue: int = 8) -> None:
        self.max_concurrency = max(1, int(max_concurrency))
        self.max_queue = max(0, int(max_queue))
        self._sem = asyncio.Semaphore(self.max_concurrency)
        self._state_lock = threading.Lock()
        self._in_flight = 0
        self._waiting = 0

    def snapshot(self) -> dict:
        return {
            "max_concurrency": self.max_concurrency,
            "max_queue": self.max_queue,
            "in_flight": self._in_flight,
            "waiting": self._waiting,
        }

    async def acquire(self, queue_timeout_s: float = 10.0, *, stage: str = "tts") -> None:
        """슬롯 하나 잡기. 대기열 초과 → GateBusy, 시간 초과 → GateTimeout."""
        with self._state_lock:
            # 빈 슬롯이 있으면 대기열 길이와 상관없이 바로 들어간다
            busy = self._in_flight >= self.max_concurrency
            if busy and self._waiting >= self.max_queue:
                raise GateBusy(stage=stage)
            self._waiting += 1
        try:
            await asyncio.wait_for(self._sem.acquire(), timeout=max(0.0, float(queue_timeout_s)))
        except TimeoutError as e:
            raise GateTimeout(stage=stage) from e
        finally:
            with self._state_lock:
                self._waiting -= 1
        with self._state_lock:
            self._in_flight += 1

    def release(self) -> None:
        with self._state_lock:
            if self._in_flight > 0:
                self._in_flight -= 1
        self._sem.release()

    @contextlib.asynccontextmanager
    async def slot(
        self, queue_timeout_s: float = 10.0, *, stage: str = "tts"
    ) -> AsyncIterator[None]:
        await self.acquire(queue_timeout_s, stage=stage)
        try:
            yield
        finally:
            self.release()

    def reset(self) -> None:
        """테스트·재시작용. 비동기 루프 안에서 새로 만든다."""
        self._sem = asyncio.Semaphore(self.max_concurrency)
        self._in_flight = 0
        self._waiting = 0


async def run_with_timeout(
    fn: Callable,
    timeout_s: float,
    *args,
    stage: str = "tts",
    **kwargs,
):
    """블로킹 추론을 스레드에서 실행하고 최대 시간을 건다. 넘으면 RequestTimeout(504)."""
    call = functools.partial(fn, *args, **kwargs)
    try:
        return await asyncio.wait_for(asyncio.to_thread(call), timeout=float(timeout_s))
    except TimeoutError as e:
        raise RequestTimeout(stage=stage) from e


class ThreadGate:
    """동시 추론 수·대기열을 제한하는 **스레드용** 게이트 (``ConcurrencyGate``와 같은 규칙).

    - 빈 슬롯이 있으면 대기열 길이와 상관없이 바로 들어간다.
    - 슬롯이 꽉 찼고 대기열도 꽉 찼으면 기다리지 않고 ``GateBusy``(429).
    - 대기 시간이 넘으면 ``GateTimeout``(503).
    """

    def __init__(self, max_concurrency: int = 1, max_queue: int = 8) -> None:
        self.max_concurrency = max(1, int(max_concurrency))
        self.max_queue = max(0, int(max_queue))
        self._sem = threading.BoundedSemaphore(self.max_concurrency)
        self._state_lock = threading.Lock()
        self._in_flight = 0
        self._waiting = 0

    def snapshot(self) -> dict:
        return {
            "max_concurrency": self.max_concurrency,
            "max_queue": self.max_queue,
            "in_flight": self._in_flight,
            "waiting": self._waiting,
        }

    def acquire(self, queue_timeout_s: float = 10.0, *, stage: str = "tts") -> None:
        """슬롯 하나 잡기. 대기열 초과 → GateBusy, 시간 초과 → GateTimeout."""
        with self._state_lock:
            busy = self._in_flight >= self.max_concurrency
            if busy and self._waiting >= self.max_queue:
                raise GateBusy(stage=stage)
            self._waiting += 1
        try:
            ok = self._sem.acquire(timeout=max(0.0, float(queue_timeout_s)))
        finally:
            with self._state_lock:
                self._waiting = max(0, self._waiting - 1)
        if not ok:
            raise GateTimeout(stage=stage)
        with self._state_lock:
            self._in_flight += 1

    def release(self) -> None:
        with self._state_lock:
            if self._in_flight <= 0:
                return
            self._in_flight -= 1
        self._sem.release()

    @contextlib.contextmanager
    def slot(self, queue_timeout_s: float = 10.0, *, stage: str = "tts") -> Iterator[None]:
        self.acquire(queue_timeout_s, stage=stage)
        try:
            yield
        finally:
            self.release()

    def reset(self) -> None:
        """테스트·재시작용."""
        self._sem = threading.BoundedSemaphore(self.max_concurrency)
        self._in_flight = 0
        self._waiting = 0


def run_blocking_with_timeout(
    fn: Callable,
    timeout_s: float,
    *args,
    stage: str = "tts",
    **kwargs,
):
    """블로킹 추론을 작업 스레드에 맡기고 최대 시간을 건다. 넘으면 RequestTimeout(504).

    ``run_with_timeout``(asyncio)과 같은 응답 규칙이다. 넘어도 스레드는 끝날 때까지 돌지만
    응답은 바로 돌려준다.
    """
    call = functools.partial(fn, *args, **kwargs)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voice-free-call")
    try:
        future = executor.submit(call)
        try:
            return future.result(timeout=max(0.001, float(timeout_s)))
        except TimeoutError as e:
            future.cancel()
            raise RequestTimeout(stage=stage) from e
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def rss_mb() -> float:
    """현재 프로세스 RSS(MB). /proc이 없으면 ru_maxrss로 대신한다."""
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024.0, 1)
    except OSError:
        pass
    try:
        return round(peak_rss_mb(), 1)
    except Exception:  # noqa: BLE001
        return 0.0


def peak_rss_mb() -> float:
    """최대 RSS(MB). Linux는 KiB, macOS는 B 단위라 구분한다."""
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return round(usage / (1024.0 * 1024.0), 1)
    return round(usage / 1024.0, 1)
