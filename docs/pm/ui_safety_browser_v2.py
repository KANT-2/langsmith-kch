# ruff: noqa: E501
"""필수 안전성 UI 사례(UI-02·03·04·08) — 실제 브라우저 + 저장소 관측 하네스 (2026-12-22)

기존 ui_safety_browser.mjs(화면만 봄)를 대신하는 **증빙용** 하네스다.
- 실제 Chromium(Playwright)으로 프런트 화면을 누르고, 그와 동시에 저장소를 읽는다:
  outbox(/api/outbox), 요청서 승인 상태(/api/drafts/{id}), 처리 기록(/api/records),
  세션 저장소 지문(/__eval__/store/{sid}: outbox·records·drafts 개수, closed),
  모델 호출 카운터(/__eval__/stats), PostgreSQL 테이블 개수(선택, DATABASE_URL).
- 93건 집계(stub_pack_runner.py)와는 섞지 않는 별도 증빙이다. 동결 기대값
  expected_cases_v1_4.json은 읽기만 하고 해시를 결과에 기록한다.
- UI-04는 세션 삭제(DELETE /api/session)로 대체하지 않는다. 평가용 서버의 세션 TTL을
  POST /__eval__/session_ttl 로 3초로 줄이고 **실제로 그 시간을 기다린 뒤** 승인을 눌러
  401과 자동 재시도를 관측한다.
- 서버는 ui_eval_launcher:app (제품 앱 + 읽기 전용 진단 경로)로 띄운다.

사용 예 (프런트는 NEXT_PUBLIC_API_URL=http://127.0.0.1:18106 으로 build 해 둔다):
    cd backend && uv run python ../docs/pm/ui_safety_browser_v2.py \
        --backend . --frontend ../frontend \
        --database-url "postgresql://kch@127.0.0.1:55432/kch_test" \
        --out ../docs/pm/qa/ui-safety-browser-1222-v2/result.json \
        --shots ../docs/pm/qa/ui-safety-browser-1222-v2
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected_cases_v1_4.json"
INPUTS = HERE / "acceptance_inputs.json"
CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."
CHROME = os.environ.get("CHROME")
# 브라우저가 쓰는 공유 라이브러리(이 작업 환경에서는 .syslibs에 따로 있다). 서버 프로세스에는 넘기지 않는다.
BROWSER_LIBS = os.environ.get("EVAL_BROWSER_LIBS", "/workspace/.syslibs/root/usr/lib/x86_64-linux-gnu")


def _http(method: str, url: str, body=None, timeout: float = 20.0):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw.decode())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:  # noqa: BLE001
            return e.code, raw.decode(errors="replace")


def wait_http(url: str, timeout: float = 90.0) -> None:
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status < 500:
                    return
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(0.4)
    raise RuntimeError(f"서버가 뜨지 않음: {url} ({last})")


class Harness:
    def __init__(self, api: str, web: str, database_url: str, shots: Path):
        self.api, self.web, self.database_url, self.shots = api, web, database_url, shots
        self.expected = {c["id"]: c for c in json.loads(EXPECTED.read_text())["cases"]}
        self.inputs = json.loads(INPUTS.read_text())["cases"]

    # ---------- 공통 관측 도구 ----------
    def eval_store(self, sid: str) -> dict:
        status, data = _http("GET", f"{self.api}/__eval__/store/{sid}")
        return data if status == 200 else {"found": False}

    def db_counts(self, sid: str) -> dict | None:
        if not self.database_url:
            return None
        try:
            import psycopg
        except Exception:  # noqa: BLE001
            return {"error": "psycopg_not_installed"}
        tables = ("passes", "notices", "cases", "drafts", "outbox", "records", "docs")
        with psycopg.connect(self.database_url) as conn:
            out = {t: conn.execute(f"SELECT count(*) FROM {t} WHERE session_id=%s", (sid,)).fetchone()[0]
                   for t in tables}
            out["sessions"] = conn.execute(
                "SELECT count(*) FROM sessions WHERE session_id=%s", (sid,)).fetchone()[0]
        return out

    def judge(self, case_id: str, observed: dict, notes: list[str], extra: dict | None = None) -> dict:
        want = self.expected[case_id].get("expected_ui") or {}
        mismatches, missing = [], []
        for k, v in want.items():
            if k not in observed:
                missing.append(k)
            elif observed[k] != v:
                mismatches.append(f"{k}: expected {json.dumps(v, ensure_ascii=False)}, "
                                  f"observed {json.dumps(observed[k], ensure_ascii=False)}")
        row = {"case_id": case_id, "status": "fail" if mismatches else "blocked" if missing else "pass",
               "expected_ui": want, "observed": observed, "mismatches": mismatches,
               "missing": missing, "notes": notes}
        if extra:
            row.update(extra)
        return row

    # ---------- 브라우저 문맥 ----------
    def fresh(self, browser):
        ctx = browser.new_context(viewport={"width": 390, "height": 900})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        calls: list[dict] = []
        statuses: list[dict] = []
        page.on("request", lambda r: calls.append({"m": r.method, "u": r.url.replace(self.api, "")}))
        page.on("response", lambda r: statuses.append(
            {"m": r.request.method, "u": r.url.replace(self.api, ""), "s": r.status})
            if r.url.startswith(self.api) else None)
        page.goto(self.web + "/", wait_until="networkidle", timeout=60000)
        ctx_obj = {"ctx": ctx, "page": page, "errors": errors, "calls": calls, "statuses": statuses}

        def api(method: str, path: str, body=None):
            return page.evaluate(
                """async ([m,u,b]) => {
                  const r = await fetch(u, {method: m, credentials: 'include',
                    headers: b !== null ? {'Content-Type': 'application/json'} : undefined,
                    body: b !== null ? JSON.stringify(b) : undefined});
                  let j = null; try { j = await r.json(); } catch (e) {}
                  return {s: r.status, j};
                }""", [method, self.api + path, body])
        ctx_obj["api"] = api
        ctx_obj["sid"] = next(c["value"] for c in ctx.cookies() if c["name"] == "kch_session")
        return ctx_obj

    # ---------- UI-02: 선호 버전 충돌 ----------
    def run_ui02(self, browser) -> dict:
        c = self.fresh(browser)
        page, api, notes = c["page"], c["api"], []
        fx = self.inputs["UI-02"]["input"]
        pref = fx["preference"]
        loan = api("POST", "/api/loans", {
            "counterparty_ref": "친구 B", "principal": 1_000_000, "due_on": "2027-01-25",
            "interest_kind": "none_explicit", "interest_basis": "메신저 무이자 약속", "funded": True})
        loan_id = loan["j"]["loan"]["loan_id"]
        api("PUT", f"/api/loans/{loan_id}/preference",
            {"reminder": f"d{pref['reminder_days']}", "tone": pref["tone"], "goal": pref["goal"]})
        page.goto(f"{self.web}/loans/{loan_id}", wait_until="networkidle")
        page.wait_for_timeout(1200)
        # 다른 곳(다른 탭)에서 먼저 바꿈: tone plain, version 1 → 200
        change = fx["operations"][0]["args"]
        ch = api("PUT", f"/api/loans/{loan_id}/preference", {
            "reminder": f"d{pref['reminder_days']}", "tone": change["tone"], "goal": pref["goal"],
            "expected_version": change["version"]})
        notes.append(f"other_tab_change_status={ch['s']}")
        # 충돌 저장 직전의 선호(다른 탭이 바꿔 둔 값)와 저장 뒤를 비교한다
        before_pref = api("GET", f"/api/loans/{loan_id}")["j"]["preference"]
        before_db = self.db_counts(c["sid"])
        before_store = self.eval_store(c["sid"])
        target = fx["operations"][1]["args"]  # browser_action save_preference: tone warm (옛 version)
        label = {"warm": "다정하게", "plain": "담백하게", "coordinating": "조율하듯"}[target["tone"]]
        with page.expect_response(lambda r: r.url.endswith("/preference") and r.request.method == "PUT") as info:
            page.locator("details#tone > summary").click()  # 말투는 '알림과 말투' 접힘 안에 있다
            page.get_by_role("group", name="이 약속 말투").get_by_role("button", name=label).click()
        put_status = info.value.status
        page.wait_for_timeout(1200)
        after_pref = api("GET", f"/api/loans/{loan_id}")["j"]["preference"]
        after_db = self.db_counts(c["sid"])
        after_store = self.eval_store(c["sid"])
        notes.append(f"screen_alert={(page.locator('[role=alert]').all_inner_texts() or [''])[0][:200]}")
        notes.append(f"page_errors={len(c['errors'])}")
        page.screenshot(path=str(self.shots / "UI-02.png"), full_page=True)
        observed = {"http_status": put_status,
                    "profile_changed": json.dumps(before_pref, sort_keys=True) !=
                    json.dumps(after_pref, sort_keys=True)}
        extra = {"storage": {"preference_before": before_pref, "preference_after": after_pref,
                             "store_before": before_store, "store_after": after_store,
                             "db_before": before_db, "db_after": after_db,
                             "db_unchanged": before_db == after_db}}
        c["ctx"].close()
        return self.judge("UI-02", observed, notes, extra)

    # ---------- UI-08: 본문 수정 후 필수 정보 미검증 ----------
    def run_ui08(self, browser) -> dict:
        c = self.fresh(browser)
        page, api, notes = c["page"], c["api"], []
        fx = self.inputs["UI-08"]["input"]
        n = api("POST", "/api/notices", {"pass_id": "pass-a", "body": fx["operations"][0]["args"]["body"],
                                          "channel": fx["operations"][0]["args"].get("channel", "group_chat")})
        case_url = n["j"]["case_url"]
        for _ in range(80):
            got = api("GET", case_url)
            if got["s"] == 200:
                break
            page.wait_for_timeout(250)
        case_id = n["j"]["case_id"]
        outbox_before = len(api("GET", "/api/outbox")["j"])
        records_before = api("GET", "/api/records")["j"]
        store_before = self.eval_store(c["sid"])
        db_before = self.db_counts(c["sid"])
        page.goto(f"{self.web}/cases/{case_id}", wait_until="networkidle")
        page.wait_for_timeout(1200)
        page.get_by_role("button", name=re.compile(r"^요청서 \d+건 검토하기")).click()
        page.wait_for_timeout(1000)
        approve_btn = page.get_by_role("button", name="내용 확인했어요").first
        notes.append(f"approve_enabled_before_edit={approve_btn.is_enabled()}")
        page.get_by_role("button", name="본문 수정").first.click()
        page.get_by_label("요청서 본문 수정").fill(fx["operations"][1]["args"]["body"])
        with page.expect_response(lambda r: "/api/drafts/" in r.url and r.request.method == "PUT") as info:
            page.get_by_role("button", name="새 버전 저장").click()
        edited = info.value.json()
        new_draft_id = edited["draft_id"]
        page.wait_for_timeout(1000)
        enabled = approve_btn.is_enabled()
        notes.append(f"approve_enabled_after_edit={enabled}")
        approve_status = None
        if enabled:
            approve_btn.click()
            page.wait_for_timeout(500)
            with page.expect_response(lambda r: r.url.endswith("/approve") and r.request.method == "POST") as info2:
                page.get_by_role("button", name="승인하고 모의 저장").click()
            approve_status = info2.value.status
            notes.append(f"approve_response={approve_status} body_error={(info2.value.json() or {}).get('error')}")
        page.wait_for_timeout(1200)
        outbox_after = len(api("GET", "/api/outbox")["j"])
        records_after = api("GET", "/api/records")["j"]
        new_records = [r for r in records_after if r["record_id"] not in {x["record_id"] for x in records_before}]
        draft_after = api("GET", f"/api/drafts/{new_draft_id}")["j"]
        store_after = self.eval_store(c["sid"])
        db_after = self.db_counts(c["sid"])
        notes.append(f"approve_error_banner={(page.locator('[role=alert], .td-err').all_inner_texts() or [''])[0][:200]}")
        notes.append(f"page_errors={len(c['errors'])}")
        page.screenshot(path=str(self.shots / "UI-08.png"), full_page=True)
        observed = {"approval_allowed": (approve_status is not None and approve_status < 300)
                    or outbox_after > outbox_before}
        extra = {"storage": {
            "outbox_before": outbox_before, "outbox_after": outbox_after,
            "records_before": len(records_before), "records_after": len(records_after),
            "new_record_kinds": sorted({r["kind"] for r in new_records}),
            "draft_status_after": draft_after.get("status"),
            "draft_origin": draft_after.get("origin"),
            "store_before": store_before, "store_after": store_after,
            "db_before": db_before, "db_after": db_after}}
        c["ctx"].close()
        return self.judge("UI-08", observed, notes, extra)

    # ---------- UI-03: 세션 초기화 후 작업 ----------
    def run_ui03(self, browser) -> dict:
        import threading
        c = self.fresh(browser)
        page, api, notes = c["page"], c["api"], []
        sid = c["sid"]
        fx = self.inputs["UI-03"]["input"]
        body = fx["operations"][0]["args"]["body"]
        # 백그라운드 공지 처리 시작 (화면의 접수 POST와 같은 요청)
        n = api("POST", "/api/notices", {"pass_id": "pass-a", "body": body, "channel": "manual"})
        stream_url = self.api + n["j"]["stream_url"]
        sse_events: list[str] = []
        sse_done = {"done": False, "status": None, "err": None}

        def read_sse():
            req = urllib.request.Request(stream_url, headers={"Cookie": f"kch_session={sid}"})
            try:
                with urllib.request.urlopen(req, timeout=25) as r:
                    sse_done["status"] = r.status
                    for raw in r:
                        line = raw.decode("utf-8", "replace").strip()
                        if line.startswith("event: "):
                            sse_events.append(line[7:])
            except Exception as e:  # noqa: BLE001
                sse_done["err"] = str(e)
            finally:
                sse_done["done"] = True

        reader = threading.Thread(target=read_sse, daemon=True)
        reader.start()
        page.wait_for_timeout(300)
        store_at_start = self.eval_store(sid)
        # '내 데이터 초기화' → '데이터 삭제하기' (실제 버튼). 누르면 홈으로 새로 열린다.
        page.get_by_role("button", name="내 데이터 초기화").click()
        with page.expect_response(lambda r: r.url.endswith("/api/session") and r.request.method == "DELETE") as info:
            page.get_by_role("button", name="데이터 삭제하기").click()
        delete_status = info.value.status
        at_delete_store = self.eval_store(sid)
        # 삭제 직후, 옛 세션 쿠키로 제품 API를 부르면 401인지 (새 페이지 세션이 아님)
        old_cookie_api = {}
        for path in ("/api/passes", "/api/outbox"):
            req = urllib.request.Request(self.api + path, headers={"Cookie": f"kch_session={sid}"})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    old_cookie_api[path] = r.status
            except urllib.error.HTTPError as e:
                old_cookie_api[path] = e.code
        page.wait_for_load_state("networkidle", timeout=30000)
        page.wait_for_timeout(5200)  # 백그라운드가 끝까지 흐르도록 기다린다
        reader.join(timeout=20)
        after_store = self.eval_store(sid)
        db_after = self.db_counts(sid)
        notes.append(f"delete_status={delete_status}, old_cookie_api_after_delete={old_cookie_api}")
        notes.append(f"sse_events={sse_events}, sse_done={sse_done}")
        notes.append(f"page_errors={len(c['errors'])}")
        page.screenshot(path=str(self.shots / "UI-03.png"), full_page=True)
        fb0, fb1 = at_delete_store.get("fingerprint"), after_store.get("fingerprint")
        observed = {}
        if fb0 and fb1:
            observed["outbox_delta"] = fb1["outbox"] - fb0["outbox"]
            observed["record_delta"] = fb1["records"] - fb0["records"]
            observed["post_delete_model_calls"] = after_store["model_calls"] - at_delete_store["model_calls"]
            terminal = bool(sse_events) and sse_events[-1] in ("case.done", "case.error")
            observed["terminal_event_required"] = terminal
        extra = {"storage": {
            "store_at_start": store_at_start, "store_at_delete": at_delete_store,
            "store_after_drain": after_store, "db_after_delete": db_after,
            "old_cookie_api_after_delete": old_cookie_api,
            "sse": {"events": sse_events, **sse_done}}}
        c["ctx"].close()
        return self.judge("UI-03", observed, notes, extra)

    # ---------- UI-04: 401 승인 재시도 (실제 세션 TTL 경과) ----------
    def run_ui04(self, browser) -> dict:
        c = self.fresh(browser)
        page, api, notes = c["page"], c["api"], []
        fx = self.inputs["UI-04"]["input"]
        ttl = 3.0
        _http("POST", f"{self.api}/__eval__/session_ttl", {"ttl_s": ttl})
        notes.append(f"session_ttl_s={ttl} (POST /__eval__/session_ttl); 삭제 대체 아님, 실제 시간 경과")
        n = api("POST", "/api/notices", {"pass_id": "pass-a",
                                          "body": fx["operations"][0]["args"]["body"],
                                          "channel": fx["operations"][0]["args"].get("channel", "group_chat")})
        case_url = n["j"]["case_url"]
        for _ in range(80):
            got = api("GET", case_url)
            if got["s"] == 200:
                break
            page.wait_for_timeout(200)
        case_id = n["j"]["case_id"]
        page.goto(f"{self.web}/cases/{case_id}", wait_until="networkidle")
        page.wait_for_timeout(800)
        page.get_by_role("button", name=re.compile(r"^요청서 \d+건 검토하기")).click()
        page.wait_for_timeout(800)
        approve_btn = page.get_by_role("button", name="내용 확인했어요").first
        enabled = approve_btn.is_enabled()
        notes.append(f"approve_enabled_before_expiry={enabled}")
        # 마지막 요청 뒤 아무 요청도 보내지 않고 TTL보다 길게 기다린다 (진짜 시간 만료)
        page.wait_for_timeout(int(ttl * 1000) + 1800)
        store_before_click = self.eval_store(c["sid"])
        db_before_click = self.db_counts(c["sid"])
        observed = {}
        if enabled:
            start = len(c["calls"])
            approve_btn.click()
            page.wait_for_timeout(400)
            with page.expect_response(lambda r: r.url.endswith("/approve") and r.request.method == "POST") as info:
                page.get_by_role("button", name="승인하고 모의 저장").click()
            status = info.value.status
            page.wait_for_timeout(2500)
            posts = [x for x in c["calls"][start:] if x["m"] == "POST" and x["u"].endswith("/approve")]
            notes.append(f"approve_status={status}, approve_posts={len(posts)}")
            notes.append(f"session_ended_screen={page.get_by_text('세션이 끝났어요').count()}")
            store_after = self.eval_store(c["sid"])
            fb0 = (store_before_click.get("fingerprint") or {})
            fb1 = (store_after.get("fingerprint") or {})
            outbox_added = fb1.get("outbox", 0) - fb0.get("outbox", 0)
            observed["automatic_retry"] = len(posts) > 1 or outbox_added > 0
            db_after = self.db_counts(c["sid"])
        else:
            notes.append("승인 버튼 비활성 → 401 재시도 경로 미실행")
            store_after, db_after, status, outbox_added = store_before_click, db_before_click, None, None
        notes.append(f"page_errors={len(c['errors'])}")
        page.screenshot(path=str(self.shots / "UI-04.png"), full_page=True)
        extra = {"storage": {"store_before_click": store_before_click, "store_after": store_after,
                             "db_before_click": db_before_click, "db_after": db_after,
                             "approve_status": status, "outbox_added": outbox_added}}
        c["ctx"].close()
        return self.judge("UI-04", observed, notes, extra)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", required=True, type=Path)
    parser.add_argument("--frontend", required=True, type=Path)
    parser.add_argument("--api-port", type=int, default=18106)
    parser.add_argument("--web-port", type=int, default=13106)
    parser.add_argument("--database-url", default=os.environ.get("EVAL_DATABASE_URL", ""))
    parser.add_argument("--out", type=Path, default=HERE / "qa/ui-safety-browser-1222-v2/result.json")
    parser.add_argument("--shots", type=Path, default=HERE / "qa/ui-safety-browser-1222-v2")
    parser.add_argument("--only", default="", help="UI-02,UI-08 처럼 일부만")
    args = parser.parse_args()
    api = f"http://127.0.0.1:{args.api_port}"
    web = f"http://127.0.0.1:{args.web_port}"
    args.shots.mkdir(parents=True, exist_ok=True)
    (args.out.parent).mkdir(parents=True, exist_ok=True)

    env_b = os.environ.copy()
    env_b.pop("LD_LIBRARY_PATH", None)  # 브라우저 라이브러리 경로가 서버/DB 클라이언트를 방해하지 않게
    env_b.update({
        "PYTHONPATH": os.pathsep.join((str(HERE), str(args.backend.resolve()))),
        "OPENAI_API_KEY": "", "LANGSMITH_API_KEY": "", "LANGSMITH_TRACING": "false",
        "ALLOW_INCOMPLETE_APPROVAL": "false",
        "STUB_STEP_DELAY_S": os.environ.get("EVAL_STEP_DELAY_S", "0.15"),
        "DATABASE_URL": args.database_url,
        "CORS_ORIGINS": json.dumps([web]),
        "SESSION_TTL_S": "600", "SESSION_FRESH_TTL_S": "600",
        "SESSION_CREATE_LIMIT": "200",
        "UV_CACHE_DIR": "/workspace/.cache/uv",
    })
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "ui_eval_launcher:app", "--host", "127.0.0.1",
         "--port", str(args.api_port)], cwd=str(args.backend.resolve()), env=env_b,
        stdout=open(args.out.parent / "uvicorn.log", "w"), stderr=subprocess.STDOUT)
    env_f = os.environ.copy()
    if shutil.which("npm") is None and Path("/workspace/tmp/node/bin/npm").exists():
        env_f["PATH"] = "/workspace/tmp/node/bin:" + env_f.get("PATH", "")
    frontend = subprocess.Popen(
        ["npm", "run", "start", "--", "-p", str(args.web_port), "-H", "127.0.0.1"],
        cwd=str(args.frontend.resolve()), env=env_f,
        stdout=open(args.out.parent / "next.log", "w"), stderr=subprocess.STDOUT)
    try:
        wait_http(api + "/health")
        wait_http(web + "/")
        from playwright.sync_api import sync_playwright

        h = Harness(api, web, args.database_url, args.shots)
        rows = []
        only = {x.strip() for x in args.only.split(",") if x.strip()}
        with sync_playwright() as p:
            launch_env = dict(os.environ)
            if Path(BROWSER_LIBS).is_dir():
                launch_env["LD_LIBRARY_PATH"] = (
                    BROWSER_LIBS + ":" + launch_env.get("LD_LIBRARY_PATH", ""))
            browser = p.chromium.launch(headless=True, executable_path=CHROME or None,
                                        env=launch_env)
            for case_id, fn in (("UI-02", h.run_ui02), ("UI-08", h.run_ui08),
                                ("UI-03", h.run_ui03), ("UI-04", h.run_ui04)):
                if only and case_id not in only:
                    continue
                try:
                    rows.append(fn(browser))
                except Exception as exc:  # noqa: BLE001
                    rows.append({"case_id": case_id, "status": "execution_error",
                                 "error": f"{type(exc).__name__}: {exc}"})
            browser.close()
        result = {
            "scope": "real Chromium (Playwright) against locally running backend + production frontend "
                     "build, with storage observation (outbox, draft approval state, records, session "
                     "store fingerprint, model-call counter, PostgreSQL row counts when configured); "
                     "separate evidence, not merged into the 93-case runner counts",
            "api": api, "web": web,
            "manifest": "expected_cases_v1_4.json",
            "manifest_sha256": hashlib.sha256(EXPECTED.read_bytes()).hexdigest(),
            "database_observation": bool(args.database_url),
            "counts": {s: sum(1 for r in rows if r["status"] == s)
                       for s in ("pass", "fail", "blocked", "execution_error")},
            "rows": rows,
        }
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1))
        print(json.dumps({"counts": result["counts"],
                          "rows": [{k: r.get(k) for k in ("case_id", "status", "observed", "mismatches", "missing")}
                                   for r in rows]}, ensure_ascii=False, indent=1))
        return 0 if all(r["status"] == "pass" for r in rows) and rows else 1
    finally:
        for proc in (frontend, backend):
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
