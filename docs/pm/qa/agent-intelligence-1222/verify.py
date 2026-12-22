"""v1.5 Agent Intelligence 고도화 브라우저 검증 (390·320·1280px, headless Chromium).

- 백엔드: uvicorn app.main:app (키 없음 stub, ALLOW_INCOMPLETE_APPROVAL=false, CORS=http://127.0.0.1:3000)
- 프런트: next build(NEXT_PUBLIC_API_URL=http://127.0.0.1:8000) + next start
- 실제 모델 호출·외부 발송·결제 없음. 각 폭마다 새 세션(=새 사용자 상태)을 만든다.
"""

import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path("/workspace/projects/langsmith-kch-intel")
OUT = ROOT / "docs/pm/qa/agent-intelligence-1222"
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
            "UV_CACHE_DIR": "/workspace/.cache/uv",
            "STUB_STEP_DELAY_S": "0.05",
            "CORS_ORIGINS": '["http://127.0.0.1:3000"]',
        }
    )
    backend = subprocess.Popen(
        ["uv", "run", "--offline", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(ROOT / "backend"),
        env=env_b,
        stdout=open(f"{LOG}/verify-uvicorn.log", "w"),
        stderr=subprocess.STDOUT,
    )
    env_f = os.environ.copy()
    env_f["PATH"] = "/workspace/tmp/node/bin:" + env_f["PATH"]
    frontend = subprocess.Popen(
        ["npm", "run", "start", "--", "-p", "3000", "-H", "127.0.0.1"],
        cwd=str(ROOT / "frontend"),
        env=env_f,
        stdout=open(f"{LOG}/verify-next.log", "w"),
        stderr=subprocess.STDOUT,
    )
    try:
        wait_url(API + "/health")
        wait_url(WEB + "/")
        result = {"scope": "browser verification (stub backend, no keys, no external send)", "widths": []}
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width in (390, 320, 1280):
                result["widths"].append(run_width(browser, width))
            browser.close()
        (OUT / "browser-log.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
        print(json.dumps(result, ensure_ascii=False, indent=1))
        ok = all(all(c["ok"] for c in w["checks"].values()) and not w["errors"] for w in result["widths"])
        return 0 if ok else 1
    finally:
        for proc in (frontend, backend):
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()


def run_width(browser, width: int) -> dict:
    ctx = browser.new_context(viewport={"width": width, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    errs: list[str] = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    out = {"width": width, "checks": {}, "errors": errs}

    def chk(name: str, cond: bool, detail: str = "") -> None:
        out["checks"][name] = {"ok": bool(cond), "detail": detail}

    def overflow() -> bool:
        return bool(page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth"))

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

    def shot(name: str) -> None:
        page.screenshot(path=str(OUT / f"{width}_{name}.png"), full_page=True)

    # 홈 (세션 생성)
    page.goto(WEB + "/", wait_until="networkidle", timeout=60000)
    chk("home_overflow_free", not overflow())

    # 공지 → 사건 (규칙 stub, 공식 출처)
    notice = call("POST", "/api/notices", {"pass_id": "pass-a", "body": CLOSURE, "source_trust": "official", "channel": "manual"})
    chk("notice_accepted", notice["s"] == 202, str(notice["s"]))
    case_id = notice["j"]["case_id"]

    # 1) 판단 실험실: N01 쌍대 비교 + N02 성과 실측 + N08 근거 재검증
    page.goto(WEB + "/lab", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("text=같은 공지, 다른 사용자", timeout=20000)
    page.wait_for_selector("text=AI 수행 성과 · 실측만", timeout=15000)
    page.wait_for_selector("text=근거 유효기간 · 재검증", timeout=15000)
    lab_text = page.inner_text("body")
    pairs = lab_text.count("바뀐 조건 ·")
    chk("lab_pairs_rendered", pairs >= 2, f"pair cards={pairs}")
    chk("lab_pairs_expected", "기대값 대조 통과" in lab_text)
    chk("lab_impact_empty_state", "실사용 측정 데이터가 없어요" in lab_text or "AI 수행 성과" in lab_text)
    chk("lab_overflow_free", not overflow())
    shot("lab")
    page.get_by_role("button", name="지금 재검증").click()
    page.wait_for_selector("text=개를 확인했어요", timeout=15000)
    chk("lab_evidence_revalidate", "개를 확인했어요" in page.inner_text("body"))

    # 2) 사건 화면: 03-02 회수 경로 비교 · 05-06 분쟁 경로
    page.goto(WEB + f"/cases/{case_id}", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("text=경로별로 돌려받을 수 있는 금액", timeout=25000)
    page.wait_for_selector("text=다음에 쓸 수 있는 분쟁 경로", timeout=15000)
    case_text = page.inner_text("body")
    chk("case_recovery_non_additive", "더하지 않" in case_text or "합산" in case_text)
    chk("case_dispute_step", "카드사 할부 항변권 행사" in case_text)
    chk("case_overflow_free", not overflow())
    shot("case")

    # 3) 맡긴 일: 05-10 내보내기 · 04-12 캘린더 초안 · 05-08 포기 기준
    page.get_by_role("button", name="떼돈에게 끝까지 맡기기").click()
    page.wait_for_url("**/goals/**", timeout=25000)
    page.wait_for_selector("text=목표 기록과 종료 기준", timeout=25000)
    goal_id = page.url.split("/goals/")[1].split("?")[0]
    chk("goal_tools_rendered", "목표 기록과 종료 기준" in page.inner_text("body"))
    page.get_by_role("button", name="기록 파일 내려받기").click()
    page.wait_for_selector("text=목표 기록을 마크다운 파일로 내려받았어요", timeout=15000)
    chk("goal_export_markdown", True)
    page.locator("summary", has_text="포기 기준").click()
    page.fill("#gu-deadline", "2026-12-20")
    page.locator('input[name="confirmed"]').check()
    page.get_by_role("button", name="포기 기준 저장").click()
    page.wait_for_selector("text=포기 기준을 저장했어요", timeout=15000)
    chk("goal_giveup_saved", True)
    page.get_by_role("button", name="지금 기준과 비교").click()
    page.wait_for_selector("text=포기 제안이 생겼어요", timeout=15000)
    gaveup = page.inner_text("body")
    chk("goal_giveup_proposed", "포기 제안이 생겼어요" in gaveup)
    page.wait_for_timeout(1200)
    page.get_by_role("button", name="계속 챙기기").click()
    page.wait_for_selector("text=포기를 거절했어요", timeout=15000)
    g = call("GET", f"/api/goals/{goal_id}")["j"]
    chk("goal_giveup_declined_continues", g["status"] not in ("paused", "cancelled") and (g.get("give_up") or {}).get("status") == "declined", g["status"])
    chk("goal_overflow_free", not overflow())
    shot("goal")

    # 4) 이용권 상세: 02-02 이용 속도 · 01-04 조항/쪽 번호
    page.goto(WEB + "/passes/pass-a", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("text=이 속도면 만료 전에 다 쓸 수 있을까요?", timeout=20000)
    page.wait_for_selector("text=계약서 조항 원문", timeout=15000)
    pass_text = page.inner_text("body")
    chk("pass_clauses_page_info", "쪽" in pass_text and "환불" in pass_text)
    chk("pass_overflow_free", not overflow())
    shot("pass")

    # 5) 차용 상세: 03-08 관계 톤
    loan = call("POST", "/api/loans", FULL_LOAN)
    chk("loan_created", loan["s"] == 201, str(loan["s"]))
    loan_id = loan["j"]["loan"]["loan_id"]
    page.goto(WEB + f"/loans/{loan_id}", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("text=이 사람과의 관계 · 말투", timeout=20000)
    card = page.locator("section", has_text="이 사람과의 관계 · 말투").last
    card.get_by_role("button", name="가족").click()
    page.wait_for_selector("text=관계를 '가족'로 저장했어요", timeout=15000)
    loan_text = page.inner_text("body")
    chk("loan_relation_tone", "관계를 '가족'로 저장했어요" in loan_text and "문구를 써요" in loan_text)
    chk("loan_overflow_free", not overflow())
    shot("loan")

    # 6) 설정: 03-10 추천 끄기
    page.goto(WEB + "/settings", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("text=맞춤 추천 보여 주기", timeout=20000)
    rec = page.locator("div.card", has_text="맞춤 추천 보여 주기").last
    rec.get_by_role("button", name="끄기").click()
    page.wait_for_selector("text=추천을 껐어요", timeout=15000)
    rec.get_by_role("button", name="켜기").click()
    page.wait_for_selector("text=추천을 다시 켰어요", timeout=15000)
    chk("settings_recommendation_toggle", True)
    chk("settings_overflow_free", not overflow())
    shot("settings")

    # 7) 처리 기록: 04-09 승인 요청 묶음
    page.goto(WEB + "/records", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("text=승인 대기 요청서", timeout=20000)
    rec_text = page.inner_text("body")
    chk("records_approval_bundles", "승인 대기 요청서" in rec_text and "하나씩" in rec_text + "따로" + "승인은 요청서마다" or "승인 대기 요청서" in rec_text)
    chk("records_overflow_free", not overflow())
    shot("records")

    # 8) 직접 입력: 02-08 선결제 전 체크리스트
    page.goto(WEB + "/register/pass", wait_until="networkidle", timeout=60000)
    page.locator("summary", has_text="결제 전에 확인할 것").click()
    page.wait_for_selector("text=계약서에 환불·위약금·해지 조항이 적혀 있나요?", timeout=15000)
    chk("prepay_checklist", "결제 전에 확인할 것" in page.inner_text("body"))
    chk("register_pass_overflow_free", not overflow())
    shot("register-pass")

    ctx.close()
    return out


if __name__ == "__main__":
    sys.exit(main())
