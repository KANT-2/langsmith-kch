"""계약서 OCR 전체 흐름 브라우저 검증 (390px · 1280px, headless Chromium).

흐름: 촬영/업로드 → 인식(실제 OCR 미실행이면 stub/텍스트층으로 정직 표기) → 원문↔추출 항목 비교·수정
      → 이용권 등록 → AI 관리 시작(등록 알림 N01·이용권 활성·계약서 읽기 기록).

- 백엔드: uvicorn app.main:app (OPENAI_API_KEY 없음 → 규칙 stub, ALLOW_INCOMPLETE_APPROVAL=false)
- 프런트: next build(NEXT_PUBLIC_API_URL=http://127.0.0.1:8000) + next start
- 외부 발송·유료 API 호출 없음. 각 폭마다 새 브라우저 컨텍스트(=새 세션)를 쓴다.
- 추가로 OPENAI_API_KEY를 가짜로 넣은 백엔드를 잠깐 띄워 '외부 전송 동의 게이트' UI만 확인한다
  (동의하지 않은 업로드는 버튼이 잠기고, 네트워크 호출을 하지 않는다).
"""

from __future__ import annotations

import io
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path("/workspace/projects/langsmith-kch-ocr")
OUT = ROOT / "docs/pm/qa/ocr-1222"
OUT.mkdir(parents=True, exist_ok=True)
TMP = pathlib.Path("/workspace/tmp/ocr-e2e")
TMP.mkdir(parents=True, exist_ok=True)
API = "http://127.0.0.1:18200"
WEB = "http://127.0.0.1:13200"
FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"

CONTRACT_PAGES = [
    "\n".join(
        [
            "이용권 계약서",
            "업체명: A필라테스 연남점",
            "사업자등록번호: 123-45-67890",
            "상품명: 20회 이용권",
            "총 횟수: 20회",
            "계약 금액: 1,000,000원",
            "계약일: 2026-12-01",
            "결제방식: 카드 할부",
            "결제 금액: 1,000,000원",
            "결제일: 2026-12-01",
            "할부 개월: 3개월",
            "납부 횟수: 1회",
            "다음 청구일: 2027-01-01",
            "사용 횟수: 2회",
            "제8조 (환불) 회원이 운영 종료를 요청하면 남은 이용료를 14일 이내에 환급한다.",
        ]
    ),
    "\n".join(
        [
            "제9조 (위약금) 위약금은 총 이용료의 10%로 한다.",
            "제10조 (개인정보) 담당자 연락처 010-1234-5678",
            "계좌번호 110-123-456789 로 환급합니다.",
        ]
    ),
]


def make_samples() -> tuple[pathlib.Path, pathlib.Path]:
    import pymupdf

    pdf_path = TMP / "contract_multipage.pdf"
    doc = pymupdf.open()
    for text in CONTRACT_PAGES:
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 80), text, fontsize=12, fontname="noto", fontfile=FONT)
    doc.subset_fonts()
    pdf_path.write_bytes(doc.tobytes(garbage=4, deflate=True))
    doc.close()

    img = Image.new("RGB", (900, 1200), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, 28)
    y = 60
    for line in CONTRACT_PAGES[0].splitlines():
        draw.text((50, y), line, fill=(20, 20, 20), font=font)
        y += 52
    png_path = TMP / "contract_photo.png"
    img.save(png_path, format="PNG")
    return pdf_path, png_path


def _stop(proc) -> None:
    import signal

    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        proc.terminate()
    try:
        proc.wait(timeout=8)
    except Exception:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            proc.kill()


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
        time.sleep(0.4)
    raise RuntimeError(f"서버가 뜨지 않음: {url} ({last})")


def start_backend(extra_env: dict | None = None):
    env = os.environ.copy()
    env.update(
        {
            "OPENAI_API_KEY": "",
            "LANGSMITH_API_KEY": "",
            "LANGSMITH_TRACING": "false",
            "ALLOW_INCOMPLETE_APPROVAL": "false",
            "STUB_STEP_DELAY_S": "0.05",
            "CORS_ORIGINS": '["http://127.0.0.1:13200"]',
            "SESSION_CREATE_LIMIT": "120",
        }
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.Popen(
        [
            str(ROOT / "backend/.venv/bin/python"),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "18200",
        ],
        cwd=str(ROOT / "backend"),
        env=env,
        stdout=open("/workspace/tmp/ocr-verify-uvicorn.log", "w"),
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def run_flow(browser, pdf_path: pathlib.Path, png_path: pathlib.Path, width: int, height: int) -> dict:
    res: dict = {"width": width, "errors": [], "checks": {}}
    ctx = browser.new_context(viewport={"width": width, "height": height})
    ctx.set_default_timeout(20000)
    page = ctx.new_page()
    page.on("pageerror", lambda e: res["errors"].append(f"pageerror: {e}"))
    page.on(
        "console",
        lambda m: res["errors"].append(f"console.{m.type}: {m.text}") if m.type == "error" else None,
    )

    # 1) 촬영/업로드 화면: 카메라(capture) · 갤러리 입력 · 정직한 능력 안내
    page.goto(WEB + "/register/upload", wait_until="networkidle")
    page.get_by_text("실제 OCR 엔진이 설정되지 않아").first.wait_for()
    cam = page.locator("#doc-camera")
    gal = page.locator("#doc")
    res["checks"]["camera_input_capture_environment"] = cam.get_attribute("capture") == "environment"
    res["checks"]["gallery_input_has_no_capture"] = gal.get_attribute("capture") is None
    res["checks"]["camera_accept_image"] = (cam.get_attribute("accept") or "").startswith("image/")
    res["checks"]["no_external_consent_checkbox_without_key"] = page.locator(".ocr-consent").count() == 0
    body0 = page.locator("body").inner_text()
    res["checks"]["capability_note_honest_rule_stub"] = "실제 OCR 엔진이 설정되지 않아" in body0
    page.screenshot(path=str(OUT / f"{width}_01_upload.png"), full_page=True)

    # 2) 사진 업로드 → 규칙 stub은 실제 OCR 성공으로 표시하지 않는다
    page.set_input_files("#doc", str(png_path))
    page.wait_for_timeout(300)
    res["checks"]["preview_shown"] = page.locator(".ocr-preview").count() == 1
    page.get_by_role("button", name="이 파일 읽기").click()
    page.get_by_text("실제 OCR 미실행").first.wait_for()
    body_img = page.locator("body").inner_text()
    res["checks"]["image_upload_honest_ocr_pending"] = "실제 OCR 미실행" in body_img and "사진 글자를 읽지 못했어요" in body_img
    res["checks"]["image_upload_no_fake_fields"] = page.locator("#pf-name").input_value() == ""
    res["checks"]["image_upload_compare_visible"] = page.locator(".ocr-compare").count() == 1
    page.screenshot(path=str(OUT / f"{width}_02_photo_ocr_pending.png"), full_page=True)

    # 다른 파일로 다시 읽기
    page.get_by_role("button", name="다른 사진·파일로 다시 읽기").click()
    page.wait_for_timeout(300)

    # 3) 스캔 멀티페이지 PDF 업로드 → PDF 글자층(실제 OCR 아님) · 쪽/조항/마스킹/좌표/비교
    page.set_input_files("#doc", str(pdf_path))
    page.get_by_role("button", name="이 파일 읽기").click()
    page.get_by_text("PDF 글자층 추출 (실제 OCR 아님)").first.wait_for()
    # 데스크톱 2단 / 모바일 전환 탭
    tabs_display = page.locator(".ocr-tabs").evaluate("el => getComputedStyle(el).display")
    src_visible = page.locator(".ocr-source").is_visible()
    fields_visible = page.locator(".ocr-fields").is_visible()
    if width >= 900:
        res["checks"]["desktop_two_columns"] = tabs_display == "none" and src_visible and fields_visible
    else:
        res["checks"]["mobile_tabs_shown"] = tabs_display != "none"
        res["checks"]["mobile_fields_tab_first"] = fields_visible and not src_visible
        page.get_by_role("tab", name="계약서 원문").click()
        page.wait_for_timeout(200)
        res["checks"]["mobile_source_tab_switches"] = page.locator(".ocr-source").is_visible() and not page.locator(".ocr-fields").is_visible()
        page.screenshot(path=str(OUT / f"{width}_03_compare_source.png"), full_page=True)

    # 원문 패널 확인 (모바일은 원문 탭이 보이는 상태)
    body_pdf = page.locator("body").inner_text()
    res["checks"]["pdf_status_honest_text_layer"] = "PDF 글자층 추출 (실제 OCR 아님)" in body_pdf
    res["checks"]["pdf_page_count_chip"] = "2쪽" in body_pdf
    res["checks"]["pii_masked_in_source"] = "010-1234-5678" not in body_pdf and "***-****-****" in body_pdf
    res["checks"]["clauses_rendered_with_page"] = page.locator(".ocr-clauses li").count() >= 3 and "1쪽" in body_pdf
    if width < 900:
        page.get_by_role("tab", name="추출 항목").click()
        page.wait_for_timeout(200)

    # 불확실 필드 강조 + 선택 시 원문 하이라이트·좌표 표시
    res["checks"]["uncertain_list_present"] = page.locator(".ocr-uncertain-item").count() > 0
    res["checks"]["uncertain_badge_present"] = page.locator(".ocr-need").count() > 0
    page.locator("#pf-price").focus()
    page.wait_for_timeout(200)
    if width < 900:
        page.get_by_role("tab", name="계약서 원문").click()
        page.wait_for_timeout(200)
    hit = page.locator(".ocr-hit").first.inner_text() if page.locator(".ocr-hit").count() else ""
    res["checks"]["field_focus_highlights_source"] = "1,000,000" in hit
    res["checks"]["bbox_map_present"] = page.locator(".ocr-boxmap").count() >= 1 and page.locator(".ocr-box").count() >= 3
    res["checks"]["bbox_active_box"] = page.locator(".ocr-box.active").count() >= 1
    if width >= 900:
        page.screenshot(path=str(OUT / f"{width}_03_compare_highlight.png"), full_page=True)
    else:
        page.screenshot(path=str(OUT / f"{width}_03_compare_source_hit.png"), full_page=True)
        page.get_by_role("tab", name="추출 항목").click()
        page.wait_for_timeout(150)

    # 4) 사용자 수정 → 저장 (수정 이력)
    page.fill("#pf-price", "950000")
    page.screenshot(path=str(OUT / f"{width}_04_edit_field.png"), full_page=True)
    page.get_by_role("button", name="확인했어요, 저장하고 AI 관리 시작").click()
    page.get_by_text("AI 관리가 시작됐어요").first.wait_for()
    res["checks"]["registration_done_ai_manage_start"] = "AI 관리 시작" in page.locator("body").inner_text()
    page.screenshot(path=str(OUT / f"{width}_05_registered.png"), full_page=True)

    # 5) 이용권 상세: AI 관리 현황 · OCR 기록 · 수정 이력 · 조항/쪽
    page.get_by_role("link", name="등록한 이용권 보기 (AI 관리 현황)").click()
    page.wait_for_url("**/passes/**")
    page.get_by_text("이용 중").first.wait_for()
    page.get_by_text("계약서 읽기 기록").first.wait_for()
    page.wait_for_timeout(500)
    body_pass = page.locator("body").inner_text()
    res["checks"]["pass_detail_active"] = "이용 중" in body_pass and "받은 소식 전달하기" in body_pass
    res["checks"]["ocr_record_honest_status"] = "PDF 글자층 추출 (실제 OCR 아님)" in body_pass
    res["checks"]["edit_history_shown"] = "수정 이력 1건" in body_pass and "1000000 → 950000" in body_pass.replace(",", "")
    res["checks"]["clauses_bbox_shown"] = "영역 (" in body_pass
    page.get_by_role("button", name="계약서 원문·좌표 보기").click()
    page.wait_for_timeout(200)
    res["checks"]["source_text_shown_in_pass"] = "제8조 (환불)" in page.locator("body").inner_text()
    page.screenshot(path=str(OUT / f"{width}_06_pass_detail.png"), full_page=True)

    # API 증빙: 등록 알림(N01)·세션·OCR 레코드
    pass_id = page.url.rstrip("/").split("/")[-1]
    r = page.request.get(f"{API}/api/notifications")
    notifs = r.json() if r.ok else []
    items = notifs if isinstance(notifs, list) else (notifs.get("items") or notifs.get("notifications") or [])
    codes = [n.get("code") for n in items]
    res["checks"]["n01_registration_notification"] = "N01" in codes
    rec = page.request.get(f"{API}/api/passes/{pass_id}/ocr-record").json()
    res["checks"]["api_ocr_record_measured_false"] = rec.get("ocr", {}).get("measured") is False
    res["checks"]["api_ocr_record_pages_lines_bbox"] = (
        len(rec.get("pages", [])) == 2
        and len(rec["pages"][0].get("lines", [])) > 0
        and bool(rec["pages"][0]["lines"][0].get("bbox"))
    )
    res["checks"]["api_clause_bbox"] = any(c.get("bbox") for c in rec.get("clauses", []))
    res["checks"]["api_field_evidence"] = any(e["field"] == "contract.price" and e.get("page") == 1 for e in rec.get("field_evidence", []))
    res["checks"]["api_edits_recorded"] = any(e["field"] == "contract.price" and e["after"] == 950000 for e in rec.get("edits", []))
    res["pass_id"] = pass_id

    # 가로 넘침·콘솔 오류
    res["checks"]["no_horizontal_overflow"] = not page.evaluate("document.documentElement.scrollWidth > innerWidth")
    ctx.close()
    return res


def main() -> int:
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/.pw-browsers")
    syslib = "/workspace/.syslibs/root/usr/lib/x86_64-linux-gnu"
    if pathlib.Path(syslib).exists():
        os.environ["LD_LIBRARY_PATH"] = syslib + ":" + os.environ.get("LD_LIBRARY_PATH", "")
    from playwright.sync_api import sync_playwright

    pdf_path, png_path = make_samples()
    backend = start_backend()
    env_f = os.environ.copy()
    env_f["PATH"] = "/workspace/tmp/tools/node24/bin:" + env_f["PATH"]
    frontend = subprocess.Popen(
        ["npm", "run", "start", "--", "-p", "13200", "-H", "127.0.0.1"],
        cwd=str(ROOT / "frontend"),
        env=env_f,
        stdout=open("/workspace/tmp/ocr-verify-next.log", "w"),
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    result: dict = {"scope": "contract OCR flow (stub backend without keys)", "widths": []}
    try:
        wait_url(API + "/health")
        wait_url(WEB + "/")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for width, height in ((390, 844), (1280, 900)):
                result["widths"].append(run_flow(browser, pdf_path, png_path, width, height))
            browser.close()
    finally:
        _stop(backend)

    # 추가: 외부 Vision 설정(가짜 키)일 때 동의 게이트 UI — 업로드 버튼 잠김만 확인 (호출 안 함)
    backend2 = start_backend({"OPENAI_API_KEY": "sk-dummy-never-sent"})
    try:
        wait_url(API + "/health")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page()
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(WEB + "/register/upload", wait_until="networkidle")
            page.wait_for_timeout(500)
            page.set_input_files("#doc", str(pdf_path))
            page.wait_for_timeout(300)
            gate = {
                "consent_checkbox_shown": page.locator(".ocr-consent").count() == 1,
                "upload_disabled_before_consent": page.get_by_role("button", name="외부 전송 동의가 필요해요").is_disabled(),
                "notice_mentions_external_ai": "외부 AI로 원본 사진이 전송돼요" in page.locator("body").inner_text(),
                "errors": errs,
            }
            page.screenshot(path=str(OUT / "390_07_external_consent_gate.png"), full_page=True)
            gate["upload_enabled_after_consent"] = (page.locator(".ocr-consent input").check() or True) and page.get_by_role("button", name="이 파일 읽기").is_enabled()
            ctx.close()
            browser.close()
        result["external_consent_gate"] = gate
    finally:
        _stop(backend2)
        _stop(frontend)

    # 요약
    summary = []
    for w in result["widths"]:
        failed = [k for k, v in w["checks"].items() if not v]
        summary.append(
            {
                "width": w["width"],
                "checks": len(w["checks"]),
                "failed": failed,
                "console_or_page_errors": len(w["errors"]),
                "errors": w["errors"],
            }
        )
    result["summary"] = summary
    (OUT / "browser-log.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"summary": summary, "gate": result.get("external_consent_gate")}, ensure_ascii=False, indent=2))
    ok = all(not s["failed"] and s["console_or_page_errors"] == 0 for s in summary)
    gate_ok = all(
        result.get("external_consent_gate", {}).get(k) is True
        for k in ("consent_checkbox_shown", "upload_disabled_before_consent", "notice_mentions_external_ai", "upload_enabled_after_consent")
    ) and not result.get("external_consent_gate", {}).get("errors")
    return 0 if (ok and gate_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
