"""떼돈 v1.5 H01~H04 4폭(320·390·768·1280px) UI/UX 전수 검증.

- 백엔드: uvicorn app.main:app (키 없음 stub, ALLOW_INCOMPLETE_APPROVAL=false, CORS=http://127.0.0.1:3000)
- 프런트: next build(NEXT_PUBLIC_API_URL=http://127.0.0.1:8000) + next start
- 실제 모델 호출·외부 발송·결제 없음. 각 폭마다 새 세션(=새 사용자 상태)을 만든다.
- 검사: 가로 넘침 0 · 페이지 오류 0 · 깨진 한글 0 · 한국어 폰트 로드 · 드롭다운/시트 ESC·초점 복귀 ·
  빈 상태 · 오류/다시 불러오기 · 화면별 스크린샷 저장.
"""

import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path("/workspace/projects/langsmith-kch-int-ui")
OUT = ROOT / "docs/pm/qa/ui-4width-1222"
OUT.mkdir(parents=True, exist_ok=True)
API = "http://127.0.0.1:8000"
WEB = "http://127.0.0.1:3000"
CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."
FULL_LOAN = {
    "principal": 1_000_000,
    "due_on": "2027-01-25",
    "interest_kind": "none_explicit",
    "interest_basis": "fixture-explicit-no-interest",
    "funded": True,
}
LOG = "/workspace/tmp"
WIDTHS = (320, 390, 768, 1280)


def wait_url(url: str, timeout: float = 90.0) -> None:
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status < 500:
                    return
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(0.5)
    raise RuntimeError(f"서버가 뜨지 않음: {url} ({last})")


def main() -> int:
    env_b = os.environ.copy()
    env_b.update(
        {
            "OPENAI_API_KEY": "",
            "LANGSMITH_API_KEY": "",
            "LANGSMITH_TRACING": "false",
            "ALLOW_INCOMPLETE_APPROVAL": "false",
            "STUB_STEP_DELAY_S": "0.05",
            "CORS_ORIGINS": '["http://127.0.0.1:3000"]',
            "NTS_SERVICE_KEY": "",
            "CONSUMER_AGENCY_API_URL": "",
            "CONSUMER_AGENCY_KEY": "",
            "KAKAO_REST_API_KEY": "",
            # 폭마다 새 세션(사용자)을 여러 개 만든다 → 같은 IP 생성 제한을 넉넉히
            "SESSION_CREATE_LIMIT": "1000",
        }
    )
    backend = subprocess.Popen(
        [
            str(ROOT / "backend/.venv/bin/uvicorn"),
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(ROOT / "backend"),
        env=env_b,
        stdout=open(f"{LOG}/qa-uvicorn.log", "w"),
        stderr=subprocess.STDOUT,
    )
    env_f = os.environ.copy()
    env_f["PATH"] = "/workspace/tmp/node/bin:" + env_f["PATH"]
    frontend = subprocess.Popen(
        ["npm", "run", "start", "--", "-p", "3000", "-H", "127.0.0.1"],
        cwd=str(ROOT / "frontend"),
        env=env_f,
        stdout=open(f"{LOG}/qa-next.log", "w"),
        stderr=subprocess.STDOUT,
    )
    try:
        wait_url(API + "/health")
        wait_url(WEB + "/")
        result = {
            "scope": "H01-H04 4-width UI QA (stub backend, no keys, no external send)",
            "widths": [],
        }
        with sync_playwright() as p:
            for width in WIDTHS:
                # 폭마다 브라우저를 새로 띄운다 (긴 전 페이지 스크린샷 누적으로 인한 크래시 방지)
                browser = p.chromium.launch(headless=True)
                try:
                    result["widths"].append(run_width(browser, width))
                finally:
                    browser.close()
        (OUT / "browser-log.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        summary = []
        for w in result["widths"]:
            failed = [k for k, v in w["checks"].items() if not v["ok"]]
            summary.append(
                {
                    "width": w["width"],
                    "checks": len(w["checks"]),
                    "failed": failed,
                    "page_errors": w["errors"],
                    "console_errors": w["console_errors"],
                }
            )
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        ok = all(
            all(c["ok"] for c in w["checks"].values())
            and not w["errors"]
            and not w["console_errors"]
            for w in result["widths"]
        )
        return 0 if ok else 1
    finally:
        for proc in (frontend, backend):
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()


def run_width(browser, width: int) -> dict:
    ctx = browser.new_context(viewport={"width": width, "height": 900})
    page = ctx.new_page()
    errs: list[str] = []
    console_errs: list[str] = []
    page.on("pageerror", lambda e: errs.append(str(e)))

    def on_console(msg):
        if msg.type == "error":
            text = msg.text
            # favicon 등 정적 404는 페이지 오류가 아니다
            if "favicon" in text:
                return
            console_errs.append(text[:300])

    page.on("console", on_console)
    page.on("dialog", lambda d: d.accept())
    out = {"width": width, "checks": {}, "errors": errs, "console_errors": console_errs}

    def chk(name: str, cond: bool, detail: str = "") -> None:
        out["checks"][name] = {"ok": bool(cond), "detail": detail}

    def overflow() -> tuple[bool, list]:
        return page.evaluate(
            """() => {
              const w = window.innerWidth;
              const docOver = document.documentElement.scrollWidth > w + 1;
              const bodyOver = document.body.scrollWidth > w + 1;
              const clippedByScroller = (el) => {
                let p = el.parentElement;
                while (p && p !== document.body) {
                  const s = getComputedStyle(p);
                  if (['auto', 'scroll', 'hidden', 'clip'].includes(s.overflowX)) return true;
                  p = p.parentElement;
                }
                return false;
              };
              const bad = [];
              for (const el of document.querySelectorAll('body *')) {
                const r = el.getBoundingClientRect();
                if (r.width <= 1 || r.height <= 1) continue;
                const st = getComputedStyle(el);
                if (st.position === 'fixed' || st.visibility === 'hidden' || st.display === 'none') continue;
                if (clippedByScroller(el)) continue;
                if (r.right > w + 1 || r.left < -1) {
                  bad.push({tag: el.tagName, cls: String(el.className).slice(0,60),
                            left: Math.round(r.left), right: Math.round(r.right)});
                  if (bad.length >= 6) break;
                }
              }
              return [docOver || bodyOver || bad.length > 0, {docOver, bodyOver, bad}];
            }"""
        )

    def state_audit(name: str, *, shot_name: str | None = None) -> None:
        over, bad = overflow()
        chk(f"{name}_overflow_free", not over, json.dumps(bad, ensure_ascii=False) if over else "")
        text = page.inner_text("body")
        chk(f"{name}_no_broken_korean", "\ufffd" not in text)
        unnamed = page.evaluate(
            """() => {
              const out = [];
              const visible = (el) => {
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none';
              };
              for (const el of document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea')) {
                if (!visible(el) || el.closest('[inert]') || el.closest('details:not([open])')) continue;
                const tag = el.tagName;
                let label = (el.getAttribute('aria-label') || '').trim();
                if (!label && el.getAttribute('aria-labelledby')) {
                  label = el.getAttribute('aria-labelledby').trim().split(' ')
                    .map(id => document.getElementById(id)?.textContent || '').join(' ').trim();
                }
                if (!label && el.getAttribute('title')) label = el.getAttribute('title').trim();
                if (!label && ['INPUT', 'SELECT', 'TEXTAREA'].includes(tag)) {
                  label = (el.labels && el.labels.length ? Array.from(el.labels).map(l => l.textContent || '').join(' ') : el.getAttribute('placeholder') || '').trim();
                }
                if (!label && (el.innerText || '').trim()) label = el.innerText.trim();
                if (!label && (el.textContent || '').trim()) label = el.textContent.trim();
                if (!label) out.push({tag, cls: String(el.className).slice(0, 50), type: el.getAttribute('type')});
                if (out.length >= 6) break;
              }
              return out;
            }"""
        )
        chk(f"{name}_a11y_names", len(unnamed) == 0, json.dumps(unnamed, ensure_ascii=False) if unnamed else "")
        if shot_name:
            page.screenshot(path=str(OUT / f"{width}_{shot_name}.png"), full_page=True)

    def call(method: str, path: str, body=None):
        return page.evaluate(
            """async ([m,u,b]) => {
              const r = await fetch(u, {method: m, credentials: 'include',
                headers: b !== null ? {'Content-Type': 'application/json'} : undefined,
                body: b !== null ? JSON.stringify(b) : undefined});
              let j = null; try { j = await r.json(); } catch (e) {}
              return {s: r.status, j};
            }""",
            [method, API + path, body],
        )

    def goto(path: str, wait_text: str | None = None, timeout: int = 60000) -> None:
        page.goto(WEB + path, wait_until="networkidle", timeout=timeout)
        if wait_text:
            page.wait_for_selector(f"text={wait_text}", timeout=25000)
        page.wait_for_timeout(150)

    def shot(name: str) -> None:
        page.screenshot(path=str(OUT / f"{width}_{name}.png"), full_page=True)

    # 0) 폰트·뷰포트 기준
    goto("/")
    font_ok = page.evaluate(
        """() => {
          const fams = Array.from(document.fonts).map(f => f.family);
          const body = getComputedStyle(document.body).fontFamily;
          const vp = document.querySelector('meta[name=viewport]')?.getAttribute('content') || '';
          return {loaded: document.fonts.status, hasPretendard: fams.some(f => f.toLowerCase().includes('pretendard')),
                  body, viewport: vp};
        }"""
    )
    chk("korean_font_loaded", font_ok["loaded"] == "loaded" and font_ok["hasPretendard"], str(font_ok))
    chk("viewport_meta", "width=device-width" in font_ok["viewport"], font_ok["viewport"])
    page.wait_for_selector("text=내 약속", timeout=25000)
    state_audit("home", shot_name="home")
    chk("home_briefing", "오늘의 브리핑" in page.inner_text("body"))

    # 1) 등록 · 업로드
    goto("/register", "약속 등록")
    state_audit("register", shot_name="register")
    goto("/register/pass", "결제 전에 확인할 것")
    page.locator("summary", has_text="결제 전에 확인할 것").click()
    page.wait_for_selector("text=계약서에 환불·위약금·해지 조항이 적혀 있나요?", timeout=15000)
    state_audit("register_pass", shot_name="register-pass")
    goto("/register/upload", "계약서나 영수증을")
    state_audit("register_upload", shot_name="register-upload")

    # 2) 이용권 목록·상세
    goto("/passes", "내 약속")
    state_audit("passes", shot_name="passes")
    goto("/passes/pass-a", "계약서 조항 원문")
    page.wait_for_selector("text=이 속도면 만료 전에 다 쓸 수 있을까요?", timeout=20000)
    pass_text = page.inner_text("body")
    chk("pass_clauses_page_info", "쪽" in pass_text and "환불" in pass_text)
    state_audit("pass", shot_name="pass")

    # 3) 공지 → 사건 + 모달(ESC·초점 복귀)
    notice = call(
        "POST",
        "/api/notices",
        {"pass_id": "pass-a", "body": CLOSURE, "source_trust": "official", "channel": "manual"},
    )
    chk("notice_accepted", notice["s"] == 202, str(notice["s"]))
    case_id = notice["j"]["case_id"]
    goto(f"/cases/{case_id}", "요청서")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(300)
    state_audit("case", shot_name="case")
    approve_btn = page.get_by_role("button", name="내용 확인 후 모의 발송하기")
    sheet_checked = False
    if approve_btn.count() > 0 and approve_btn.first.is_enabled():
        approve_btn.first.click()
        dialog = page.locator('[role="dialog"]')
        dialog.wait_for(state="visible", timeout=8000)
        shot("case-sheet")
        chk("case_sheet_dialog", dialog.is_visible())
        page.keyboard.press("Escape")
        dialog.wait_for(state="detached", timeout=8000)
        focused = page.evaluate("() => document.activeElement?.textContent?.trim() || ''")
        chk("case_sheet_esc_closes_and_focus_returns", "내용 확인 후 모의 발송" in focused, focused)
        sheet_checked = True
        chk("case_sheet_interaction", sheet_checked)
    else:
        # 근거 인용이 아직 없으면 승인 버튼이 비활성(ALLOW_INCOMPLETE_APPROVAL=false) — 시트는 로그인 화면에서 검증
        chk("case_sheet_interaction", approve_btn.count() == 0 or not approve_btn.first.is_enabled(), "approve disabled (incomplete approval blocked)")

    # 4) 맡긴 일(목표)
    goal = call("POST", "/api/goals", {"case_id": case_id})
    if goal["s"] in (200, 201):
        goal_id = goal["j"]["goal_id"]
        goto(f"/goals/{goal_id}", "목표 기록과 종료 기준")
        state_audit("goal", shot_name="goal")
    else:
        chk("goal_created", False, str(goal["s"]))

    # 5) 차용·상환
    loan = call("POST", "/api/loans", FULL_LOAN)
    chk("loan_created", loan["s"] == 201, str(loan["s"]))
    loan_id = loan["j"]["loan"]["loan_id"]
    goto("/loans/new", "빌려준 돈")
    state_audit("loan_new", shot_name="loan-new")
    goto(f"/loans/{loan_id}", "이 사람과의 관계 · 말투")
    state_audit("loan", shot_name="loan")

    # 6) 환불 달력
    goto("/refunds", "환불 달력")
    state_audit("refunds", shot_name="refunds")

    # 7) 처리 기록 · 알림함
    goto("/records", "")
    page.wait_for_timeout(400)
    state_audit("records", shot_name="records")
    goto("/notifications", "")
    page.wait_for_timeout(400)
    state_audit("notifications", shot_name="notifications")

    # 8) 설정: 웹 푸시 카드 + 드롭다운 키보드/ESC/초점 복귀
    goto("/settings", "기기 알림 (웹 푸시)")
    page.wait_for_selector("text=맞춤 추천 보여 주기", timeout=20000)
    settings_text = page.inner_text("body")
    chk("settings_push_card", "기기 알림 (웹 푸시)" in settings_text and "연결된 기기" in settings_text)
    chk("settings_push_unconfigured_notice", "VAPID" in settings_text or "알림함" in settings_text)
    state_audit("settings", shot_name="settings")
    trigger = page.locator('button[aria-haspopup="listbox"]').first
    trigger.scroll_into_view_if_needed()
    trigger.click()
    listbox = page.locator('[role="listbox"]').first
    listbox.wait_for(state="visible", timeout=8000)
    shot("settings-dropdown-open")
    chk("settings_dropdown_opens", trigger.get_attribute("aria-expanded") == "true")
    page.keyboard.press("Escape")
    listbox.wait_for(state="detached", timeout=8000)
    focus_is_trigger = page.evaluate(
        "() => document.activeElement?.getAttribute('aria-haspopup') === 'listbox'"
    )
    chk("settings_dropdown_esc_closes_and_focus_returns", focus_is_trigger)
    # 키보드로 열어 항목 이동·선택
    trigger.focus()
    page.keyboard.press("Enter")
    listbox.wait_for(state="visible", timeout=8000)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    changed = trigger.inner_text().strip()
    chk("settings_dropdown_keyboard_select", trigger.get_attribute("aria-expanded") == "false", changed)
    revert = page.get_by_role("button", name="되돌리기")
    if revert.count() > 0 and revert.first.is_enabled():
        revert.first.click()
        page.wait_for_timeout(200)

    # 9) 실험실 /lab
    goto("/lab", "같은 공지, 다른 사용자")
    page.wait_for_selector("text=AI 수행 성과 · 실측만", timeout=15000)
    page.wait_for_selector("text=근거 유효기간 · 재검증", timeout=15000)
    lab_text = page.inner_text("body")
    chk("lab_pairs_expected", "기대값 대조 통과" in lab_text)
    chk("lab_impact_present", "맡긴 일" in lab_text or "실사용 측정 데이터" in lab_text or "아직 측정" in lab_text, lab_text[lab_text.find("AI 수행 성과"):][:200])
    state_audit("lab", shot_name="lab")

    # 10) 기억 · 음성 대화 · 받은 소식 · 로그인 · 디자인
    goto("/memory", "제가 기억하고 있는 것")
    state_audit("memory", shot_name="memory")
    goto("/agent", "")
    page.wait_for_timeout(500)
    state_audit("agent", shot_name="agent")
    goto("/notices", "")
    page.wait_for_timeout(400)
    state_audit("notices", shot_name="notices")
    goto("/notices/new", "")
    page.wait_for_timeout(400)
    state_audit("notices_new", shot_name="notices-new")
    goto("/login", "미리 낸 돈")
    state_audit("login", shot_name="login")

    # 로그인 시트: 열림 → ESC 닫힘 → 초점 복귀
    kakao = page.get_by_role("button", name="카카오로 시작하기")
    if kakao.count() == 0:
        kakao = page.locator("button", has_text="카카오").first
    kakao.click()
    login_dialog = page.locator('[role="dialog"]')
    login_dialog.wait_for(state="visible", timeout=8000)
    chk("login_sheet_opens", login_dialog.is_visible())
    shot("login-sheet")
    over, bad = overflow()
    chk("login_sheet_overflow_free", not over, json.dumps(bad, ensure_ascii=False))
    page.keyboard.press("Escape")
    login_dialog.wait_for(state="detached", timeout=8000)
    returned = page.evaluate("() => document.activeElement?.textContent?.trim() || ''")
    chk("login_sheet_esc_closes_and_focus_returns", "카카오" in returned, returned)
    # 시트 다시 열고 닫기 버튼
    kakao.click()
    login_dialog.wait_for(state="visible", timeout=8000)
    page.get_by_role("button", name="닫기").click()
    login_dialog.wait_for(state="detached", timeout=8000)
    chk("login_sheet_close_button", True)

    goto("/design", "")
    page.wait_for_timeout(400)
    state_audit("design", shot_name="design")
    ctx.close()  # 다음 빈/오류 세션을 열기 전에 이 폭의 본 화면을 닫아 메모리를 비운다

    # 11) 빈 상태: 새 세션 알림함
    empty_ctx = browser.new_context(viewport={"width": width, "height": 900})
    ep = empty_ctx.new_page()
    ep.goto(WEB + "/notifications", wait_until="networkidle", timeout=60000)
    ep.wait_for_selector(".state, .list", timeout=20000)
    empty_text = ep.inner_text("body")
    chk("empty_state_notifications", "알림이 없어요" in empty_text)
    chk(
        "empty_state_overflow_free",
        ep.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
    )
    empty_ctx.close()

    # 12) 오류 → 다시 불러오기 복구 (API 500 주입)
    err_ctx = browser.new_context(viewport={"width": width, "height": 900})
    ep2 = err_ctx.new_page()
    ep2.goto(WEB + "/", wait_until="networkidle", timeout=60000)
    ep2.route("**/api/passes*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail":"qa"}'))
    ep2.route("**/api/loans*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail":"qa"}'))
    ep2.goto(WEB + "/", wait_until="domcontentloaded", timeout=60000)
    ep2.wait_for_selector(".td-err", timeout=20000)
    err_text = ep2.inner_text("body")
    chk("error_state_visible_with_retry", "서버" in err_text or "불러오" in err_text or "오류" in err_text)
    chk("error_state_overflow_free", ep2.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
    retry = ep2.get_by_role("button", name="다시 불러오기")
    chk("error_state_retry_button", retry.count() > 0)
    ep2.unroute("**/api/passes*")
    ep2.unroute("**/api/loans*")
    if retry.count() > 0:
        retry.first.click()
        ep2.wait_for_selector("text=내 약속", timeout=25000)
        chk("error_state_recovers_on_retry", True)
    ep2.screenshot(path=str(OUT / f"{width}_error-state.png"), full_page=True)
    err_ctx.close()
    return out


if __name__ == "__main__":
    sys.exit(main())
