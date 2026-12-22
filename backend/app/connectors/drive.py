"""Drive → 문서/OCR 등록 (Wave 4 / 08).

Drive의 PDF·이미지를 내려받아 Wave 1 문서 인식 intake(`passes/intake/uploads`)와 같은 흐름에 넣는다:
  파일 내려받기 → ocr.validate_upload(확장자·MIME·크기) → parser.parse → 초안 저장(pass_intake)
원본 파일은 저장하지 않는다 (초안과 텍스트 미리보기만 저장).
"""

from __future__ import annotations

from typing import Any

from app.approval.store import new_id, now
from app.connectors.google import WorkspaceError
from app.p0b import ocr_guard
from app.passes import ocr
from app.passes import registration as reg


def import_file(
    store,
    provider,
    access_token: str,
    *,
    file_id: str | None,
    max_bytes: int,
    parser,
    pass_id: str | None = None,
) -> dict[str, Any]:
    """Drive 파일 1개를 이용권 인식 초안으로 등록한다. 초안 dict(저장 완료)를 돌려준다."""
    if not file_id:
        # 사용자가 고른 파일만 가져온다. 목록에서 임의로 골라 내려받지 않는다
        raise WorkspaceError("가져올 파일을 먼저 골라 주세요", 422, "file_selection_required")
    filename, content_type, data = provider.download_drive_file(
        access_token, file_id, max_bytes=max_bytes
    )
    # Wave 1과 같은 검증: 확장자·MIME·크기. 실패하면 ocr.UploadRejected(400/413/415)
    filename, content_type = ocr.validate_upload(filename, content_type, data, max_bytes)
    meta = ocr.parser_meta(parser)
    if meta["external"]:
        # Drive 가져오기는 업로드 화면의 외부 전송 동의 게이트를 거치지 않는다 → 외부 호출 금지
        raise WorkspaceError(
            "Drive 파일은 업로드 화면에서 외부 전송에 동의한 뒤 읽어 주세요",
            428,
            "external_ocr_consent_required",
        )
    parsed = parser.parse(data, content_type, filename)
    parsed_pages = getattr(parsed, "pages", None) or []
    parsed_status = getattr(parsed, "ocr_status", None) or (
        ocr.OCR_STUB_TEXT if (parsed.text or "").strip() else ocr.OCR_PENDING
    )
    parsed_measured = bool(getattr(parsed, "measured", False))
    parsed_engine = getattr(parsed, "engine", None) or meta["engine"]
    source, draft = ocr_guard.build_source_record(
        text=parsed.text,
        draft=parsed.fields,
        parser=parsed.parser,
        pages=parsed_pages,
        ocr_status=parsed_status,
        engine=parsed_engine,
        measured=parsed_measured,
        model=getattr(parsed, "model", None),
    )
    intake: dict[str, Any] = {
        "intake_id": new_id("intake"),
        "status": "draft",
        "filename": filename,
        "content_type": content_type,
        "size_bytes": len(data),
        "parser": parsed.parser,
        "draft": draft,
        "original_draft": draft,
        "extracted": draft,
        "missing_fields": ocr.missing_fields(draft),
        "warnings": parsed.warnings,
        "quality_warnings": [],
        "quality": None,
        "text_preview": (source["source_text_masked"] or "")[:2000],
        "pages": source["pages"],
        "page_count": source["page_count"],
        "page_source": source["page_source"],
        "clauses": source["clauses"],
        "field_evidence": source["field_evidence"],
        "field_meta": source["field_meta"],
        "source_text_masked": source["source_text_masked"],
        "source_text_sha256": source["source_text_sha256"],
        "privacy": source["privacy"],
        "ocr_status": source["ocr"]["status"],
        "ocr_engine": source["ocr"]["engine"],
        "ocr_measured": source["ocr"]["measured"],
        "ocr_model": source["ocr"]["model"],
        "ocr_meta": source["ocr"],
        "edits": [],
        "revisions": [],
        "created_at": now().isoformat(),
        "source": "drive",
        "drive_file_id": file_id,
        "pass_id": pass_id,
    }
    reg.save_intake(store, ocr_guard.intake_record_to_disk_safe(intake))
    # B: Drive에서 가져온 자료도 같은 증빙 구조로 등록·후보 연결한다
    try:
        from app.v15 import evidence_links

        evidence_links.register_from_intake(store, intake, source="drive")
    except Exception:  # noqa: BLE001 — 증빙 등록 실패가 가져오기를 막지 않는다
        pass
    return intake
