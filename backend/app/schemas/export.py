"""스키마를 JSON Schema 하나로 내보낸다 (프론트 타입·fixtures 검사용).

cd backend && uv run python -m app.schemas.export > ../docs/schemas.json
"""

import json

from pydantic.json_schema import models_json_schema

from . import EXPORTED_MODELS


def build() -> dict:
    _, schema = models_json_schema(
        [(m, "validation") for m in EXPORTED_MODELS], title="선결제 지킴이 schemas"
    )
    return schema


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
