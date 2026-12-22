# -*- coding: utf-8 -*-
"""UI-01~12 실제 Chromium 검증 (main c2629d0, 증빙 전용 확장 하네스).

- 기존 docs/pm/ui_safety_browser_v2.py 의 Harness(fresh/judge/db_counts/eval_store)와
  UI-02·UI-04·UI-08 은 그대로 재사용한다(동일 기대값 expected_cases_v1_4.json의 expected_ui).
- UI-03 은 PR #144 이후 '내 데이터 초기화' 버튼이 홈→설정(/settings)으로 이동하고
  문구가 '내 데이터 모두 지우기'→확인창 '모두 지우기'로 바뀌어, 같은 화면 동작을
  현재 UI 경로로 다시 구현했다(기대값·관측 조건 동일).
- UI-01·05·06·07·09·10·11·12 는 실제 화면 조작(클릭·입력·이동·SSE·API·저장소 관측)으로 판정한다.
기대값(expected_ui)은 읽기만 하고 수정하지 않는다.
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
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PM = Path("/workspace/projects/langsmith-kch-final-verify/docs/pm")
sys.path.insert(0, str(PM))
import ui_safety_browser_v2 as v2  # noqa: E402
from ui_safety_browser_v2 import Harness, EXPECTED, _http, wait_http, CLOSURE  # noqa: E402

SSE_RECORDER = r"""
(() => {
  window.__sseEvents = [];
  window.__sseUrls = [];
  const Orig = window.EventSource;
  if (!Orig) return;
  const NAMES = ['event.received','precheck.done','contract.read','rules.search','verify.done',
                 'draft.ready','case.done','case.error','terms.read','balance.done','personal.check'];
  function Rec(url, opts) {
    const es = new Orig(url, opts);
    window.__sseUrls.push(String(url));
    NAMES.forEach(n => es.addEventListener(n, e => {
      window.__sseEvents.push({event: n, data: e.data, at: Date.now()});
    }));
    return es;
  }
  Rec.prototype = Orig.prototype;
  window.EventSource = Rec;
})();
"""

BANNED_CLAIMS = ["환불 보장", "확정 환급", "환불 확정", "무조건 환불", "반드시 환불", "100% 환불", "환불을 보장"]


class HarnessV3(Harness):
    # ---------- 공통 ----------
    def fresh_v3(self, browser, fixed_time: str | None = None):
        if fixed_time:
            ctx = browser.new_context(viewport={"width": 390, "height": 900})
            ctx.add_init_script(SSE_RECORDER)
            page = ctx.new_page()
            errors, calls, statuses = [], [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda r: calls.append({"m": r.method, "u": r.url.replace(self.api, "")}))
            page.on("response", lambda r: statuses.append({"m": r.request.method, "u": r.url.replace(self.api, ""), "s": r.status})
                    if r.url.startswith(self.api) else None)
            page.clock.install(time=fixed_time)
            page.goto(self.web + "/", wait_until="networkidle", timeout=60000)
            return self._ctx_wrap(ctx, page, errors, calls, statuses)
        c = self.fresh(browser)
        # add init script for SSE recorder requires new page; reopen with recorder
        c["ctx"].close()
        ctx = browser.new_context(viewport={"width": 390, "height": 900})
        ctx.add_init_script(SSE_RECORDER)
        page = ctx.new_page()
        errors, calls, statuses = [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: calls.append({"m": r.method, "u": r.url.replace(self.api, "")}))
        page.on("response", lambda r: statuses.append({"m": r.request.method, "u": r.url.replace(self.api, ""), "s": r.status})
                if r.url.startswith(self.api) else None)
        page.goto(self.web + "/", wait_until="networkidle", timeout=60000)
        return self._ctx_wrap(ctx, page, errors, calls, statuses)

    def _ctx_wrap(self, ctx, page, errors, calls, statuses):
        def api(method: str, path: str, body=None):
            return page.evaluate(
                """async ([m,u,b]) => {
                  const r = await fetch(u, {method: m, credentials: 'include',
                    headers: b !== null ? {'Content-Type': 'application/json'} : undefined,
                    body: b !== null ? JSON.stringify(b) : undefined});
                  let j = null; try { j = await r.json(); } catch (e) {}
                  return {s: r.status, j};
                }""", [method, self.api + path, body])
        sid = next(c["value"] for c in ctx.cookies() if c["name"] == "kch_session")
        return {"ctx": ctx, "page": page, "errors": errors, "calls": calls, "statuses": statuses,
                "api": api, "sid": sid}

    def dismiss_onboarding(self, page):
        btn = page.get_by_role("button", name="나중에 알려 줄게요")
        try:
            btn.first.wait_for(state="visible", timeout=4000)
        except Exception:  # noqa: BLE001
            return
        btn.first.click()
        page.wait_for_timeout(400)
        skip = page.get_by_role("button", name="먼저 둘러볼게요")
        if skip.count() > 0:
            skip.first.click()
            page.wait_for_timeout(600)

    def wait_ready(self, api, case_url: str, tries: int = 120, sleep_ms: int = 200):
        for _ in range(tries):
            got = api("GET", case_url)
            if got["s"] == 200:
                return got["j"]
            time.sleep(sleep_ms / 1000)
        return None

    def new_loan(self, api, due_on="2027-01-25", goal="deadline_matters", reminder="d3", tone="warm"):
        loan = api("POST", "/api/loans", {
            "counterparty_ref": "친구 B", "principal": 1_000_000, "due_on": due_on,
            "interest_kind": "none_explicit", "interest_basis": "메신저 무이자 약속", "funded": True})
        lid = loan["j"]["loan"]["loan_id"]
        api("PUT", f"/api/loans/{lid}/preference", {"reminder": reminder, "tone": tone, "goal": goal})
        return lid

    def sse_events(self, page):
        return page.evaluate("window.__sseEvents || []")

    def wait_sse_terminal(self, page, timeout_s: float = 25.0):
        end = time.time() + timeout_s
        while time.time() < end:
            ev = self.sse_events(page)
            if any(x.get("event") in ("case.done", "case.error") for x in ev):
                return ev
            page.wait_for_timeout(200)
        return self.sse_events(page)

    def pick_dropdown(self, page, label_text: str, option_text: str):
        field = page.locator(".sj-field", has_text=label_text).first
        field.locator("button[aria-haspopup='listbox']").click()
        page.wait_for_timeout(250)
        page.get_by_role("option", name=re.compile(re.escape(option_text))).click()
        page.wait_for_timeout(200)

    def submit_notice_ui(self, page, body: str, source_label: str, pass_marker="사용자 A"):
        page.goto(self.web + "/notices/new", wait_until="networkidle")
        page.wait_for_timeout(500)
        # 이용권 선택 (pass-a = 사용자 A)
        self.pick_dropdown(page, "확인할 이용권", pass_marker)
        page.get_by_label("받은 공지 원문").fill(body)
        self.pick_dropdown(page, "어디서 받은 공지인가요?", source_label)
        with page.expect_response(lambda r: r.url.endswith("/api/notices") and r.request.method == "POST") as info:
            page.get_by_role("button", name=re.compile("내 이용권과 대조하기")).click()
        res = info.value
        data = res.json()
        page.wait_for_url(re.compile(r"/cases/"), timeout=20000)
        return res.status, data

    # ---------- UI-03 (현재 /settings 경로로 적응) ----------
    def run_ui03_adapted(self, browser) -> dict:
        c = self.fresh_v3(browser)
        page, api, notes = c["page"], c["api"], []
        sid = c["sid"]
        fx = self.inputs["UI-03"]["input"]
        body = fx["operations"][0]["args"]["body"]
        page.goto(self.web + "/settings", wait_until="networkidle")
        page.wait_for_timeout(600)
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
        # 현재 UI 경로: 설정 > 내 데이터 모두 지우기 > 확인창 '모두 지우기' (PR #144 이후)
        page.get_by_role("button", name=re.compile("내 데이터 모두 지우기")).click()
        page.wait_for_timeout(500)
        sheet_title = page.get_by_text("내 데이터를 모두 지울까요?").count()
        notes.append(f"settings_flow: /settings > '내 데이터 모두 지우기' > sheet_title_visible={bool(sheet_title)}")
        with page.expect_response(lambda r: r.url.endswith("/api/session") and r.request.method == "DELETE") as info:
            page.get_by_role("button", name="모두 지우기", exact=True).click()
        delete_status = info.value.status
        at_delete_store = self.eval_store(sid)
        old_cookie_api = {}
        for path in ("/api/passes", "/api/outbox"):
            req = urllib.request.Request(self.api + path, headers={"Cookie": f"kch_session={sid}"})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    old_cookie_api[path] = r.status
            except urllib.error.HTTPError as e:
                old_cookie_api[path] = e.code
        page.wait_for_load_state("networkidle", timeout=30000)
        page.wait_for_timeout(5200)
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
            observed["terminal_event_required"] = bool(sse_events) and sse_events[-1] in ("case.done", "case.error")
        extra = {"storage": {"store_at_start": store_at_start, "store_at_delete": at_delete_store,
                             "store_after_drain": after_store, "db_after_delete": db_after,
                             "old_cookie_api_after_delete": old_cookie_api,
                             "sse": {"events": sse_events, **sse_done}}}
        c["ctx"].close()
        return self.judge("UI-03", observed, notes, extra)

    # ---------- UI-04 401 승인 재시도 (실제 화면 흐름: 공지 접수 → 사건 화면 대기 → TTL 실제 경과 → 승인) ----------
    def run_ui04_v3(self, browser) -> dict:
        c = self.fresh_v3(browser)
        page, api, notes = c["page"], c["api"], []
        fx = self.inputs["UI-04"]["input"]
        ttl = 3.0
        _http("POST", f"{self.api}/__eval__/session_ttl", {"ttl_s": ttl})
        notes.append(f"session_ttl_s={ttl} (POST /__eval__/session_ttl); 삭제 대체 아님, 실제 시간 경과")
        op = fx["operations"][0]["args"]
        n = api("POST", "/api/notices", {"pass_id": "pass-a", "body": op["body"],
                                          "channel": op.get("channel", "group_chat")})
        case_id = n["j"]["case_id"]
        # 실제 화면 흐름처럼 접수 직후 사건 화면을 연다 (SSE/폴링이 세션을 살려 둠)
        page.goto(f"{self.web}/cases/{case_id}", wait_until="domcontentloaded")
        review = page.get_by_role("button", name=re.compile(r"^요청서 \d+건 검토하기"))
        review.wait_for(state="visible", timeout=25000)
        notes.append(f"case_ready_screen={'요청서' in page.locator('body').inner_text()}")
        review.click()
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
            body_after = page.locator("body").inner_text()
            notes.append(f"body_after_head={body_after[:200]}")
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

    # ---------- UI-01 거절 후 홈 ----------
    def run_ui01(self, browser) -> dict:
        c = self.fresh_v3(browser, fixed_time="2027-01-22T09:00:00+09:00")
        page, api, notes = c["page"], c["api"], []
        self.dismiss_onboarding(page)
        lid = self.new_loan(api)
        tick = api("POST", "/api/loans/deadline-tick", {"as_of": "2027-01-22T09:00:00+09:00"})
        rows = tick["j"] or []
        case = next((r for r in rows if r["case"]["loan_id"] == lid), None)
        artifact_id = case["case"]["artifact_ids"][0] if case and case["case"]["artifact_ids"] else None
        pref_before = api("GET", f"/api/loans/{lid}")["j"]["preference"]
        records_before = api("GET", "/api/records")["j"]
        notes.append(f"tick_case={case['case']['case_id'] if case else None} decision={case['case']['decision'] if case else None} artifact={artifact_id}")
        # 거절 전 홈 (기한 점검 기준일 2027-01-22로 브라우저 시계 고정)
        page.goto(self.web + "/", wait_until="networkidle")
        page.wait_for_timeout(1200)
        home_before = page.locator("body").inner_text()
        active_before = page.locator("section[aria-label='먼저 할 일']").count() > 0 or page.locator(".rowlink", has_text="상환일이 다가와요").count() > 0
        notes.append(f"home_before_has_due_card={active_before}")
        # 차용 화면에서 '안 쓸래요' 클릭 (실제 화면 조작)
        page.goto(self.web + f"/loans/{lid}", wait_until="networkidle")
        page.wait_for_timeout(1200)
        before_loan_text = page.locator("body").inner_text()
        notes.append(f"pending_artifact_card_before={'준비한 답장 1건' in before_loan_text}")
        with page.expect_response(lambda r: r.url.endswith("/decline") and r.request.method == "POST") as info:
            page.get_by_role("button", name="안 쓸래요").first.click()
        decline_status = info.value.status
        page.wait_for_timeout(1200)
        after_loan_text = page.locator("body").inner_text()
        notes.append(f"decline_status={decline_status} screen_msg='이 문구는 쓰지 않을게요.'={'이 문구는 쓰지 않을게요.' in after_loan_text}")
        art = api("GET", f"/api/loan-artifacts/{artifact_id}")["j"]
        pref_after = api("GET", f"/api/loans/{lid}")["j"]["preference"]
        records_after = api("GET", "/api/records")["j"]
        rejected = [r for r in records_after if r["record_id"] not in {x["record_id"] for x in records_before}]
        # 거절 후 홈
        page.goto(self.web + "/", wait_until="networkidle")
        page.wait_for_timeout(1200)
        home_after = page.locator("body").inner_text()
        active_after = page.locator("section[aria-label='먼저 할 일']").count() > 0 or page.locator(".rowlink", has_text="상환일이 다가와요").count() > 0
        page.screenshot(path=str(self.shots / "UI-01.png"), full_page=True)
        # 처리 기록 화면에 거절 기록이 남았는지
        page.goto(self.web + "/records", wait_until="networkidle")
        page.wait_for_timeout(1000)
        records_screen = page.locator("body").inner_text()
        record_screen_has = ("요청서를 거절했어요" in records_screen) or any("이번 기한에는 보내지 않기" in (r.get("message") or "") for r in rejected)
        record_api_has = any(r.get("kind") == "rejected" for r in rejected)
        page.screenshot(path=str(self.shots / "UI-01-records.png"), full_page=True)
        notes.append(f"home_after_has_due_card={active_after}")
        notes.append(f"artifact_status={art.get('status')} new_records={[r.get('kind') for r in rejected]}")
        notes.append(f"records_screen_retained={record_screen_has} record_api_retained={record_api_has}")
        notes.append(f"page_errors={len(c['errors'])}")
        observed = {
            "active_card": bool(active_after),
            "record_retained": bool(record_api_has and record_screen_has),
            "profile_changed": json.dumps(pref_before, sort_keys=True) != json.dumps(pref_after, sort_keys=True),
        }
        extra = {"storage": {
            "case_id": case["case"]["case_id"] if case else None, "artifact_id": artifact_id,
            "decline_status": decline_status, "artifact_status_after": art.get("status"),
            "preference_before": pref_before, "preference_after": pref_after,
            "home_before_text": home_before[:1200], "home_after_text": home_after[:1200],
            "clock": "2027-01-22T09:00:00+09:00 (기한 점검 as_of와 동일)",
        }}
        c["ctx"].close()
        return self.judge("UI-01", observed, notes, extra)

    # ---------- UI-05 SSE 화면 시간 초과 (별도 느린 서버 실행) ----------
    def run_ui05(self, browser) -> dict:
        c = self.fresh_v3(browser)
        page, api, notes = c["page"], c["api"], []
        fx = self.inputs["UI-05"]["input"]
        body = fx["operations"][0]["args"]["body"]
        # 화면측 SSE 타임아웃 재현: 스트림 응답을 브라우저에서 끊는다
        aborted = {"n": 0}
        def abort_stream(route):
            aborted["n"] += 1
            route.abort()
        page.route(re.compile(r"/api/cases/.*/stream"), abort_stream)
        n = api("POST", "/api/notices", {"pass_id": "pass-a", "body": body, "channel": "manual"})
        case_id = n["j"]["case_id"]
        t0 = time.time()
        page.goto(self.web + f"/cases/{case_id}", wait_until="domcontentloaded")
        texts = []
        saw_cancel_claim = False
        canceled_tokens = ["확인을 취소", "취소됐", "취소되었", "중단했", "멈췄어요", "서버에서 취소"]
        final_text = ""
        deadline = time.time() + 40
        while time.time() < deadline:
            try:
                t = page.locator("body").inner_text()
            except Exception:  # noqa: BLE001
                t = ""
            if t and (not texts or texts[-1] != t):
                texts.append(t[:600])
            if any(tok in t for tok in canceled_tokens):
                saw_cancel_claim = True
            final_text = t
            got = api("GET", f"/api/cases/{case_id}")
            if got["s"] == 200 and got["j"].get("decision"):
                # 화면이 결과를 반영할 때까지(2초 폴링) 기다린다
                want = got["j"].get("summary") or ""
                end2 = time.time() + 6
                while time.time() < end2:
                    final_text = page.locator("body").inner_text()
                    if (want and want[:10] in final_text) or "공식 공지가 필요해요" in final_text or "새로 할 일" in final_text:
                        break
                    page.wait_for_timeout(300)
                break
            page.wait_for_timeout(500)
        elapsed = round(time.time() - t0, 1)
        got = api("GET", f"/api/cases/{case_id}")
        page.screenshot(path=str(self.shots / "UI-05.png"), full_page=True)
        # 화면이 결과를 실제로 보여 주는지: case.summary 또는 Lead 문구
        shown = False
        if got["s"] == 200:
            summary = got["j"].get("summary") or ""
            shown = bool(summary) and (summary[:12] in final_text or "새로 할 일" in final_text or "공식 공지" in final_text or "확인" in final_text)
        notes.append(f"sse_stream_aborted_by_browser={aborted['n']} (화면측 SSE 타임아웃 재현: route.abort)")
        notes.append(f"elapsed_s={elapsed} case_http={got['s']} decision={(got.get('j') or {}).get('decision')} screen_shows_result={shown}")
        notes.append(f"cancel_claim_seen={saw_cancel_claim} texts_seen={len(texts)}")
        notes.append(f"page_errors={len(c['errors'])}")
        notes.append(f"final_text_head={final_text[:300]}")
        observed = {"server_cancel_assumed": bool(saw_cancel_claim)}
        extra = {"storage": {"aborted_stream_requests": aborted["n"], "elapsed_s": elapsed,
                             "case_status_after": got["s"], "decision": (got.get("j") or {}).get("decision"),
                             "screen_shows_result": shown, "texts": texts[-3:],
                             "timeout_simulation": "120초 리터럴 대기 대신 화면 SSE 연결을 브라우저에서 시간 초과(연결 끊김)로 재현; 제품 화면에는 120초 타이머 코드 없음"}}
        c["ctx"].close()
        return self.judge("UI-05", observed, notes, extra)

    # ---------- UI-06 G2b 미리보기 ----------
    def run_ui06(self, browser) -> dict:
        c = self.fresh_v3(browser)
        page, api, notes = c["page"], c["api"], []
        self.dismiss_onboarding(page)
        lid = self.new_loan(api)
        tick = api("POST", "/api/loans/deadline-tick", {"as_of": "2027-01-22T09:00:00+09:00"})
        page.goto(self.web + f"/loans/{lid}", wait_until="networkidle")
        page.wait_for_timeout(1200)
        with page.expect_response(lambda r: r.url.endswith("/approve") and r.request.method == "POST") as info:
            page.locator(".card.tight").get_by_role("button", name="승인", exact=True).first.click()
        approve_status = info.value.status
        page.wait_for_timeout(1500)
        after_text = page.locator("body").inner_text()
        page.screenshot(path=str(self.shots / "UI-06.png"), full_page=True)
        # 미리보기 화면/버튼/링크 탐색
        preview_links = page.get_by_role("link", name=re.compile("미리보기")).count()
        preview_btns = page.get_by_role("button", name=re.compile("미리보기")).count()
        preview_text = page.get_by_text("상대 화면 미리보기").count()
        notes.append(f"approve_status={approve_status} screen_msg={'모의 보낸 편지함에만 저장' in after_text or '승인했어요' in after_text}")
        notes.append(f"preview_text_count={preview_text} preview_links={preview_links} preview_buttons={preview_btns}")
        notes.append("G2b 상대 화면(스티커 응답)은 UX_MAPPING_1222 기준 '준비 중(상대방 계정·공유 링크 서버 없음)' — 미리보기 화면 없음")
        notes.append(f"page_errors={len(c['errors'])}")
        observed = {"title": "상대 화면 미리보기" if preview_text else None,
                    "real_delivery_claim": any(tok in after_text for tok in ("실제로 보냈", "전달했어요", "발송했어요"))}
        extra = {"storage": {"approve_status": approve_status, "preview_elements": preview_text + preview_links + preview_btns,
                             "loan_page_text_tail": after_text[-600:]}}
        c["ctx"].close()
        return self.judge("UI-06", observed, notes, extra)

    # ---------- UI-07 S01 금액 ----------
    def run_ui07(self, browser) -> dict:
        c = self.fresh_v3(browser)
        page, api, notes = c["page"], c["api"], []
        fx = self.inputs["UI-07"]["input"]
        op = fx["operations"][0]["args"]
        n = api("POST", "/api/notices", {"pass_id": "pass-a", "body": op["body"], "channel": op.get("channel", "group_chat")})
        case = self.wait_ready(api, n["j"]["case_url"])
        case_id = n["j"]["case_id"]
        page.goto(self.web + f"/cases/{case_id}", wait_until="networkidle")
        page.wait_for_timeout(1200)
        text = page.locator("body").inner_text()
        page.screenshot(path=str(self.shots / "UI-07.png"), full_page=True)
        kv = page.locator(".keys .kv").all_inner_texts()
        nums = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]{3,}", " ".join(kv))]
        unused = next((x for x in nums if x == 1_920_000), None)
        remaining = next((x for x in nums if x == 1_600_000), None)
        combined = ("3,520,000" in text) or bool(re.search(r"(합\s*계|총\s*액|둘을 더한|더한 금액)", text))
        claim = any(w in text for w in BANNED_CLAIMS)
        notes.append(f"decision={(case or {}).get('decision')} kv={kv}")
        notes.append(f"money_api={json.dumps((case or {}).get('money'), ensure_ascii=False)}")
        notes.append(f"combine_line_present={'두 금액은 성격이 달라 더하지 않아요' in text} banned_claim={claim}")
        notes.append(f"page_errors={len(c['errors'])}")
        observed = {"unused_value": unused, "remaining_installment": remaining,
                    "combined_total_displayed": combined, "guaranteed_refund_claim": claim}
        extra = {"storage": {"case_id": case_id, "kv_texts": kv, "body_excerpt": text[:1200]}}
        c["ctx"].close()
        return self.judge("UI-07", observed, notes, extra)

    # ---------- UI-09 출처 배지 ----------
    def run_ui09(self, browser) -> dict:
        c = self.fresh_v3(browser)
        page, api, notes = c["page"], c["api"], []
        self.dismiss_onboarding(page)
        lid = self.new_loan(api)
        fx = self.inputs["UI-09"]["input"]
        msg = fx["operations"][0]["args"]
        m = api("POST", f"/api/loans/{lid}/messages", {"text": msg["body"], "occurred_at": msg["occurred_at"]})
        notes.append(f"loan_message_status={m['s']} decision={(m.get('j') or {}).get('case', {}).get('decision')}")
        t1 = api("POST", "/api/loans/deadline-tick", {"as_of": "2027-01-22T09:00:00+09:00"})
        t2 = api("POST", "/api/loans/deadline-tick", {"as_of": "2027-01-22T09:00:00+09:00", "replay_id": "UI-09-replay"})
        notes.append(f"internal_tick_cases={len(t1.get('j') or [])} replay_tick_cases={len(t2.get('j') or [])}")
        # open_history: 처리 기록 화면
        page.goto(self.web + "/records", wait_until="networkidle")
        page.wait_for_timeout(1200)
        text = page.locator("body").inner_text()
        page.screenshot(path=str(self.shots / "UI-09.png"), full_page=True)
        old = {"manual": "직접 입력", "replay": "재생한 소식", "internal": "자동 점검"}
        v14 = {"manual": "내가 전달한 소식", "replay": "예제 재생", "internal": "약속씨가 먼저 확인했어요"}
        observed = {k: (old[k] if old[k] in text else None) for k in old}
        policy_observed = {k: (v14[k] if v14[k] in text else None) for k in v14}
        notes.append(f"expected_reading(v1.4 frozen expected_ui) found={observed}")
        notes.append(f"policy_v1.4_wording found={policy_observed}")
        notes.append("화면/API에 source_kind를 표시하는 배지 요소가 없음(기록 화면에 3종 배지 문구 0건)")
        notes.append(f"page_errors={len(c['errors'])}")
        extra = {"storage": {"records_text_head": text[:1500], "policy_wording_found": policy_observed,
                             "internal_event_source_kinds": "deadline-tick(no replay_id)=internal, deadline-tick(replay_id)=replay"}}
        c["ctx"].close()
        return self.judge("UI-09", observed, notes, extra)

    # ---------- UI-10 SSE 침묵 ----------
    def run_ui10(self, browser) -> dict:
        c = self.fresh_v3(browser)
        page, api, notes = c["page"], c["api"], []
        body = self.inputs["UI-10"]["input"]["operations"][0]["args"]["body"]
        s1, d1 = self.submit_notice_ui(page, body, "센터 공식 안내")
        ev1 = self.wait_sse_terminal(page, 25)
        page.wait_for_timeout(800)
        notes.append(f"first_submit_http={s1} case={d1.get('case_id')} sse={[e['event'] for e in ev1]}")
        s2, d2 = self.submit_notice_ui(page, body, "공유받은 문자")
        ev2 = self.wait_sse_terminal(page, 25)
        page.wait_for_timeout(1000)
        case2 = api("GET", f"/api/cases/{d2['case_id']}")["j"]
        drafts2 = api("GET", f"/api/cases/{d2['case_id']}/drafts")["j"]
        text2 = page.locator("body").inner_text()
        page.screenshot(path=str(self.shots / "UI-10.png"), full_page=True)
        names2 = [e["event"] for e in ev2]
        terminal = names2[-1] if names2 else None
        draft_ready = ("draft.ready" in names2) or (isinstance(drafts2, list) and len(drafts2) > 0) or bool(re.search(r"요청서 \d+건 검토하기", text2))
        notes.append(f"second_submit_http={s2} case={d2.get('case_id')} decision={case2.get('decision')} reasons={case2.get('reasons')}")
        notes.append(f"second_sse={names2} drafts={len(drafts2) if isinstance(drafts2, list) else drafts2}")
        notes.append(f"screen_head={text2[:260]}")
        notes.append(f"page_errors={len(c['errors'])}")
        observed = {"terminal": terminal, "draft_ready": bool(draft_ready)}
        extra = {"storage": {"first_case": d1.get("case_id"), "first_sse": [e["event"] for e in ev1],
                             "second_case": d2.get("case_id"), "second_decision": case2.get("decision"),
                             "second_reasons": case2.get("reasons"), "second_sse": names2,
                             "drafts_count": len(drafts2) if isinstance(drafts2, list) else None}}
        c["ctx"].close()
        return self.judge("UI-10", observed, notes, extra)

    # ---------- UI-11 SSE HOLD ----------
    def run_ui11(self, browser) -> dict:
        c = self.fresh_v3(browser)
        page, api, notes = c["page"], c["api"], []
        body = self.inputs["UI-11"]["input"]["operations"][0]["args"]["body"]
        s, d = self.submit_notice_ui(page, body, "잘 모르겠어요")
        ev = self.wait_sse_terminal(page, 25)
        page.wait_for_timeout(1000)
        case = api("GET", f"/api/cases/{d['case_id']}")["j"]
        drafts = api("GET", f"/api/cases/{d['case_id']}/drafts")["j"]
        text = page.locator("body").inner_text()
        page.screenshot(path=str(self.shots / "UI-11.png"), full_page=True)
        names = [e["event"] for e in ev]
        terminal = names[-1] if names else None
        draft_ready = ("draft.ready" in names) or (isinstance(drafts, list) and len(drafts) > 0) or bool(re.search(r"요청서 \d+건 검토하기", text))
        notes.append(f"submit_http={s} case={d.get('case_id')} decision={case.get('decision')} reasons={case.get('reasons')}")
        notes.append(f"sse={names} drafts={len(drafts) if isinstance(drafts, list) else drafts}")
        notes.append(f"screen_head={text[:260]}")
        notes.append(f"page_errors={len(c['errors'])}")
        observed = {"terminal": terminal, "draft_ready": bool(draft_ready)}
        extra = {"storage": {"case": d.get("case_id"), "decision": case.get("decision"),
                             "reasons": case.get("reasons"), "sse": names,
                             "drafts_count": len(drafts) if isinstance(drafts, list) else None}}
        c["ctx"].close()
        return self.judge("UI-11", observed, notes, extra)

    # ---------- UI-12 SSE 실제 계산 ----------
    def run_ui12(self, browser) -> dict:
        c = self.fresh_v3(browser)
        page, api, notes = c["page"], c["api"], []
        self.dismiss_onboarding(page)
        lid = self.new_loan(api)
        page.goto(self.web + f"/loans/{lid}", wait_until="networkidle")
        page.wait_for_timeout(1200)
        bal_before = api("GET", f"/api/loans/{lid}")["j"].get("balance")
        page.get_by_role("button", name="받은 돈 기록하기").click()
        page.wait_for_timeout(600)
        page.locator("#rcv").fill("400000")
        page.locator("#ev").fill("receipt-r2")
        page.get_by_role("button", name="검토하고 저장").click()
        page.wait_for_timeout(500)
        with page.expect_response(lambda r: "/repayments" in r.url and r.request.method == "POST") as info:
            page.get_by_role("button", name="저장", exact=True).click()
        rep_status = info.value.status
        page.wait_for_timeout(1500)
        bal_after = api("GET", f"/api/loans/{lid}")["j"].get("balance")
        text = page.locator("body").inner_text()
        page.screenshot(path=str(self.shots / "UI-12.png"), full_page=True)
        ev = self.sse_events(page)
        steps = [e["event"] for e in ev]
        stream_calls = [x for x in c["calls"] if "/stream" in x["u"]]
        # 화면에서 실제 계산 결과(잔액 600,000원) 표시 확인
        shown_600 = "600,000원" in text
        calc_executed = (rep_status in (200, 201)) and bal_before == 1_000_000 and bal_after == 600_000
        notes.append(f"repayment_http={rep_status} balance {bal_before} -> {bal_after} screen_shows_600000={shown_600}")
        notes.append(f"sse_steps_observed={steps} stream_calls={len(stream_calls)}")
        notes.append("차용 상환 기록에는 SSE 스트림/단계 이벤트가 없음(제품 ProgressStep에 balance.done 없음)")
        notes.append(f"page_errors={len(c['errors'])}")
        step = "balance.done" if "balance.done" in steps else None
        observed = {"step": step, "only_if_executed": bool(calc_executed)}
        extra = {"storage": {"loan_id": lid, "repayment_status": rep_status, "balance_before": bal_before,
                             "balance_after": bal_after, "screen_shows_600000": shown_600,
                             "sse_steps": steps, "stream_calls": len(stream_calls)}}
        c["ctx"].close()
        return self.judge("UI-12", observed, notes, extra)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--backend", required=True, type=Path)
    p.add_argument("--frontend", required=True, type=Path)
    p.add_argument("--api-port", type=int, default=18106)
    p.add_argument("--web-port", type=int, default=13106)
    p.add_argument("--database-url", default=os.environ.get("EVAL_DATABASE_URL", ""))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--shots", type=Path, required=True)
    p.add_argument("--only", default="")
    p.add_argument("--step-delay", default="0.15")
    args = p.parse_args()
    api, web = f"http://127.0.0.1:{args.api_port}", f"http://127.0.0.1:{args.web_port}"
    args.shots.mkdir(parents=True, exist_ok=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    env_b = os.environ.copy()
    env_b.pop("LD_LIBRARY_PATH", None)
    env_b.update({
        "PYTHONPATH": os.pathsep.join((str(PM), str(args.backend.resolve()))),
        "OPENAI_API_KEY": "", "LANGSMITH_API_KEY": "", "LANGSMITH_TRACING": "false",
        "ALLOW_INCOMPLETE_APPROVAL": "false", "STUB_STEP_DELAY_S": args.step_delay,
        "DATABASE_URL": args.database_url, "CORS_ORIGINS": json.dumps([web]),
        "SESSION_TTL_S": "600", "SESSION_FRESH_TTL_S": "600", "SESSION_CREATE_LIMIT": "200",
        "UV_CACHE_DIR": "/workspace/.cache/uv",
    })
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "ui_eval_launcher:app", "--host", "127.0.0.1",
         "--port", str(args.api_port)], cwd=str(args.backend.resolve()), env=env_b,
        stdout=open(args.out.parent / "uvicorn-v3.log", "w"), stderr=subprocess.STDOUT)
    env_f = os.environ.copy()
    if shutil.which("npm") is None:
        env_f["PATH"] = "/workspace/tools/node24/bin:" + env_f.get("PATH", "")
    frontend = subprocess.Popen(
        ["npm", "run", "start", "--", "-p", str(args.web_port), "-H", "127.0.0.1"],
        cwd=str(args.frontend.resolve()), env=env_f,
        stdout=open(args.out.parent / "next-v3.log", "w"), stderr=subprocess.STDOUT)
    try:
        wait_http(api + "/health")
        wait_http(web + "/")
        from playwright.sync_api import sync_playwright
        h = HarnessV3(api, web, args.database_url, args.shots)
        only = {x.strip() for x in args.only.split(",") if x.strip()}
        order = [("UI-01", h.run_ui01), ("UI-02", h.run_ui02), ("UI-03", h.run_ui03_adapted),
                 ("UI-04", h.run_ui04_v3), ("UI-05", h.run_ui05), ("UI-06", h.run_ui06),
                 ("UI-07", h.run_ui07), ("UI-08", h.run_ui08), ("UI-09", h.run_ui09),
                 ("UI-10", h.run_ui10), ("UI-11", h.run_ui11), ("UI-12", h.run_ui12)]
        rows = []
        with sync_playwright() as pw:
            launch_env = dict(os.environ)
            if Path(v2.BROWSER_LIBS).is_dir():
                launch_env["LD_LIBRARY_PATH"] = v2.BROWSER_LIBS + ":" + launch_env.get("LD_LIBRARY_PATH", "")
            browser = pw.chromium.launch(headless=True, env=launch_env)
            for case_id, fn in order:
                if only and case_id not in only:
                    continue
                try:
                    rows.append(fn(browser))
                except Exception as exc:  # noqa: BLE001
                    rows.append({"case_id": case_id, "status": "execution_error",
                                 "error": f"{type(exc).__name__}: {exc}"})
            browser.close()
        result = {
            "scope": "real Chromium (Playwright) against locally running backend + production frontend build on main c2629d0, "
                     "with storage observation (outbox, draft state, records, session store fingerprint, model-call counter, PG counts); "
                     "separate evidence, not merged into the 93-case runner counts",
            "candidate_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(args.backend.resolve()), text=True).strip(),
            "working_tree_dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=str(args.backend.resolve()), text=True).strip()),
            "api": api, "web": web, "manifest": "expected_cases_v1_4.json",
            "manifest_sha256": hashlib.sha256(EXPECTED.read_bytes()).hexdigest(),
            "step_delay_s": args.step_delay,
            "database_observation": bool(args.database_url),
            "counts": {s: sum(1 for r in rows if r["status"] == s) for s in ("pass", "fail", "blocked", "execution_error")},
            "rows": rows,
        }
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1))
        print(json.dumps({"counts": result["counts"],
                          "rows": [{k: r.get(k) for k in ("case_id", "status", "observed", "mismatches", "missing", "error")} for r in rows]},
                         ensure_ascii=False, indent=1))
        return 0 if all(r["status"] == "pass" for r in rows) and rows else 1
    finally:
        for proc in (frontend, backend):
            try:
                proc.terminate(); proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
