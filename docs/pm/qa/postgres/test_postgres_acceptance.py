"""Opt-in Postgres acceptance; never uses an in-memory adapter.

Set KCH_TEST_POSTGRES_DSN to a dedicated loopback test DB ending in "_test"
and KCH_POSTGRES_ACCEPTANCE_ADAPTER to "module:factory". Run this script
with pytest in the repo's backend environment. Requires psycopg 3.

Factory(dsn) returns a context-managed production-wired adapter exposing
create_guest(), create_ready_draft(guest), get_draft(guest, draft),
approve(guest, draft), and outbox(guest). IDs are nonempty strings. A
missing/foreign draft returns None; approve returns the stable simulated
outbox item ID. outbox returns those IDs, not actual delivery receipts.
Adapter initialization must not reset stored data between processes.
Fixture creation must use synthetic data and must not call paid services.
The adapter module is team-owned; this script does not implement storage.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from pathlib import Path
from threading import Barrier

import pytest

OPS = {"create_guest", "create_ready_draft", "get_draft", "approve", "outbox"}


@pytest.fixture
def run_postgres():
    dsn = os.getenv("KCH_TEST_POSTGRES_DSN")
    factory = os.getenv("KCH_POSTGRES_ACCEPTANCE_ADAPTER")
    if not (dsn and factory):
        if os.getenv("KCH_REQUIRE_POSTGRES_ACCEPTANCE") == "1":
            pytest.fail("A real test database DSN and production-wired adapter factory are required")
        pytest.skip("Postgres acceptance requires a real test database and adapter factory")
    try:
        import psycopg
        from psycopg.conninfo import conninfo_to_dict
    except ImportError:
        pytest.fail("Install psycopg 3 and provide a valid test DSN", pytrace=False)
    try:
        cfg = conninfo_to_dict(dsn)
    except (psycopg.Error, ValueError):
        pytest.fail("Provide a valid test DSN", pytrace=False)
    if (
        cfg.get("host") not in {"127.0.0.1", "::1"}
        or cfg.get("hostaddr", cfg.get("host")) != cfg.get("host")
        or "service" in cfg
        or not cfg.get("dbname", "").endswith("_test")
    ):
        pytest.fail("Use a dedicated loopback Postgres database ending in _test", pytrace=False)
    try:
        with psycopg.connect(dsn, connect_timeout=5) as connection:
            version, database = connection.execute(
                "SELECT current_setting('server_version_num'), current_database()"
            ).fetchone()
            assert int(version) > 0 and database == cfg["dbname"]
    except psycopg.Error:
        pytest.fail("Postgres test database could not be verified", pytrace=False)

    def call(op, *args):
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--adapter-worker"],
            input=json.dumps([op, *args]), capture_output=True, text=True, timeout=30,
        )
        if proc.returncode:
            pytest.fail(f"Adapter worker failed during {op} (exit {proc.returncode})", pytrace=False)
        return json.loads(proc.stdout)

    return call


def test_api_storage_survives_process_exit_without_foreign_guest_access(run_postgres):
    call = run_postgres
    owner, other = call("create_guest"), call("create_guest")
    assert owner and other and owner != other
    draft = call("create_ready_draft", owner)
    assert draft
    # Creation worker exited; a fresh worker must read the same record.
    assert call("get_draft", owner, draft) is not None
    assert call("get_draft", other, draft) is None
    assert call("outbox", other) == []


def test_concurrent_approvals_replay_as_exactly_one_simulated_outbox_item(run_postgres):
    call = run_postgres
    owner = call("create_guest")
    draft = call("create_ready_draft", owner)
    assert call("outbox", owner) == []
    # Distinct adapter processes, not threads sharing an in-memory lock.
    start = Barrier(4, timeout=10)

    def approve_at_barrier(_):
        start.wait()
        return call("approve", owner, draft)

    with ThreadPoolExecutor(max_workers=4) as workers:
        outputs = list(workers.map(approve_at_barrier, range(4)))
    approved = outputs[0]
    assert isinstance(approved, str) and approved
    assert outputs == [approved] * 4
    assert call("outbox", owner) == [approved]
    assert call("approve", owner, draft) == approved
    assert call("outbox", owner) == [approved]


def test_disposable_postgres_daemon_restart_preserves_data(tmp_path, monkeypatch, request):
    """Never restarts the configured DB: only a test-owned private cluster."""
    required = os.getenv("KCH_REQUIRE_POSTGRES_ACCEPTANCE") == "1"
    bins = {name: shutil.which(name) for name in ("initdb", "pg_ctl", "createdb")}
    if not os.getenv("KCH_POSTGRES_ACCEPTANCE_ADAPTER") or not all(bins.values()):
        msg = "Daemon restart test requires initdb, pg_ctl, createdb and the production adapter"
        if required:
            pytest.fail(msg)
        pytest.skip(msg)
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        msg = "Run the disposable PostgreSQL test as an unprivileged user"
        if required:
            pytest.fail(msg)
        pytest.skip(msg)

    def run(name, *args):
        result = subprocess.run([bins[name], *args], capture_output=True, timeout=35)
        if result.returncode:
            pytest.fail(f"Disposable PostgreSQL {name} failed (exit {result.returncode})", pytrace=False)

    cluster = tmp_path / "cluster"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    run("initdb", "-D", str(cluster), "-U", "kch_test", "--auth=trust", "--no-locale")
    flags = f"-h 127.0.0.1 -p {port} -c unix_socket_directories="
    run("pg_ctl", "-D", str(cluster), "-l", str(tmp_path / "pg.log"), "-o", flags, "-w", "start")
    try:
        database = "kch_daemon_restart_test"
        run("createdb", "-h", "127.0.0.1", "-p", str(port), "-U", "kch_test", database)
        monkeypatch.setenv("KCH_TEST_POSTGRES_DSN", f"postgresql://kch_test@127.0.0.1:{port}/{database}")
        call = request.getfixturevalue("run_postgres")
        owner = call("create_guest")
        draft = call("create_ready_draft", owner)
        saved = call("approve", owner, draft)
        run("pg_ctl", "-D", str(cluster), "-m", "fast", "-w", "stop")
        run("pg_ctl", "-D", str(cluster), "-l", str(tmp_path / "pg.log"), "-o", flags, "-w", "start")
        assert call("get_draft", owner, draft) is not None
        assert call("outbox", owner) == [saved]
        assert call("approve", owner, draft) == saved
        assert call("outbox", owner) == [saved]
    finally:
        subprocess.run([bins["pg_ctl"], "-D", str(cluster), "-m", "fast", "-w", "stop"],
                       capture_output=True, timeout=35)


def _worker():
    op, *args = json.load(sys.stdin)
    if op not in OPS:
        raise ValueError("Unsupported acceptance operation")
    module, attribute = os.environ["KCH_POSTGRES_ACCEPTANCE_ADAPTER"].split(":", 1)
    factory = getattr(import_module(module), attribute)
    with factory(os.environ["KCH_TEST_POSTGRES_DSN"]) as adapter:
        result = getattr(adapter, op)(*args)
    print(json.dumps(result))


if __name__ == "__main__" and sys.argv[1:] == ["--adapter-worker"]:
    _worker()
