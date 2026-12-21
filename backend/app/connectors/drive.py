"""Drive → 문서/OCR 등록 (Wave 4 / 08).

Drive의 PDF·이미지를 내려받아 Wave 1 문서 인식 intake(`passes/intake/uploads`)와 같은 흐름에 넣는다:
  파일 내려받기 → ocr.validate_upload(확장자·MIME·크기) → parser.parse → 초안 저장(pass_intake)
원본 파일은 저장하지 않는다 (초안과 텍스트 미리보기만 저장).
"""

from __future__ import annotations

from typing import Any

from app.approval.store import new_id, now
from app.connectors.google import WorkspaceError
from app.passes import ocr
from app.passes import registration as reg


def _pick_file(files: list[dict[str, Any]]) -> dict[str, Any] | None:
    for f in files:
        name = str(f.get("name") or "").lower()
        ext = ("." + name.rsplit(".", 1)[-1]) if "." in name else ""
        if ext in ocr.ALLOWED_EXTENSIONS:
            return f
    return None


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
    if file_id is None:
        files = provider.list_drive_files(access_token, max_results=20)
        picked = _pick_file(files)
        if picked is None:
            raise WorkspaceError("가져올 수 있는 PDF·이미지 파일이 없어요", 404, "file_not_found")
        file_id = str(picked["file_id"])
    filename, content_type, data = provider.download_drive_file(
        access_token, file_id, max_bytes=max_bytes
    )
    # Wave 1과 같은 검증: 확장자·MIME·크기. 실패하면 ocr.UploadRejected(400/413/415)
    filename, content_type = ocr.validate_upload(filename, content_type, data, max_bytes)
    parsed = parser.parse(data, content_type, filename)
    draft = parsed.fields
    intake: dict[str, Any] = {
        "intake_id": new_id("intake"),
        "status": "draft",
        "filename": filename,
        "content_type": content_type,
        "size_bytes": len(data),
        "parser": parsed.parser,
        "draft": draft,
        "extracted": draft,
        "missing_fields": ocr.missing_fields(draft),
        "warnings": parsed.warnings,
        "text_preview": parsed.text[:2000],
        "created_at": now().isoformat(),
        "source": "drive",
        "drive_file_id": file_id,
        "pass_id": pass_id,
    }
    reg.save_intake(store, intake)
    return intake
