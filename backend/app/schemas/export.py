"""모델별 JSON Schema를 docs/schemas/<모델>.schema.json으로 내보낸다.

각 파일은 루트가 그 모델이라 그대로 검사기에 넣으면 된다 (예: Pass.schema.json으로 fixtures 검사).
스키마를 바꾸면 다시 내보내기:

    cd backend && uv run python -m app.schemas.export
"""

import json
from pathlib import Path

from . import EXPORTED_MODELS

OUT_DIR = Path(__file__).resolve().parents[3] / "docs" / "schemas"
DIALECT = "https://json-schema.org/draft/2020-12/schema"


def build() -> dict[str, dict]:
    """{"Pass": {...}, ...} — 값 하나가 독립된 JSON Schema 문서."""
    return {
        m.__name__: {"$schema": DIALECT, **m.model_json_schema(mode="validation")}
        for m in EXPORTED_MODELS
    }


def dump(schema: dict) -> str:
    return json.dumps(schema, ensure_ascii=False, indent=2) + "\n"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, schema in build().items():
        (OUT_DIR / f"{name}.schema.json").write_text(dump(schema), encoding="utf-8")
    print(f"{len(EXPORTED_MODELS)}개 → {OUT_DIR}")


if __name__ == "__main__":
    main()
