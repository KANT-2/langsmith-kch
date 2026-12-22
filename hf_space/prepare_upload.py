#!/usr/bin/env python3
"""HF 무료 Gradio Space에 올릴 폴더를 만든다 — ``hf_space/`` + ``voice_server/``.

사용 예(저장소 루트에서):
    python hf_space/prepare_upload.py /tmp/ttedon-voice-space
    # → /tmp/ttedon-voice-space/{README.md, app.py, requirements.txt, packages.txt, voice_server/}

그 폴더를 HF Space 저장소(``huggingface.co/new-space`` → SDK **Gradio** → 하드웨어 **ZeroGPU**)에
올리면 끝이다. 이 스크립트는 비밀 값·API 키를 만들거나 읽지 않는다(0원 · 키 0개).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent
SPACE_FILES = ("README.md", "app.py", "requirements.txt", "packages.txt")
VOICE_SERVER_DIR = REPO_ROOT / "voice_server"
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".ruff_cache", ".voice-cache"}
SKIP_FILES = {"Dockerfile", ".dockerignore", "requirements.txt", "requirements-openvoice.txt"}


def _copy_voice_server(dst: Path) -> list[str]:
    copied: list[str] = []
    for src in sorted(VOICE_SERVER_DIR.rglob("*")):
        rel = src.relative_to(VOICE_SERVER_DIR)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if src.is_dir():
            continue
        if rel.as_posix() in SKIP_FILES or src.suffix in (".pyc", ".pyo"):
            continue
        target = dst / "voice_server" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        copied.append(rel.as_posix())
    return copied


def prepare(dst: Path, *, force: bool = False) -> dict:
    if dst.exists():
        if not force and any(dst.iterdir()):
            raise SystemExit(f"대상 폴더가 비어 있지 않아요: {dst} (덮어쓰려면 --force)")
        if force:
            shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for name in SPACE_FILES:
        src = ROOT / name
        if not src.is_file():
            raise SystemExit(f"필요한 파일이 없어요: {src}")
        shutil.copy2(src, dst / name)
    copied = _copy_voice_server(dst)
    if "gradio_app.py" not in copied or "engines/edge_tts.py" not in copied:
        raise SystemExit("voice_server 핵심 파일이 빠졌어요 — 저장소 상태를 확인해 주세요")
    manifest = {
        "space_files": list(SPACE_FILES),
        "voice_server_files": copied,
        "free_only": True,
        "paid_apis": [],
        "secrets_included": False,
    }
    (dst / "UPLOAD_MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="HF 무료 Gradio Space 업로드 폴더 만들기")
    parser.add_argument("dest", help="비어 있는 대상 폴더 경로")
    parser.add_argument("--force", action="store_true", help="대상 폴더를 비우고 다시 만든다")
    args = parser.parse_args(argv)
    dst = Path(args.dest).expanduser().resolve()
    manifest = prepare(dst, force=args.force)
    print(f"준비 완료: {dst}")
    print(f"- Space 파일 {len(manifest['space_files'])}개: {', '.join(manifest['space_files'])}")
    print(f"- voice_server 파일 {len(manifest['voice_server_files'])}개 복사")
    print("다음: huggingface.co/new-space → SDK Gradio · 하드웨어 ZeroGPU → 이 폴더를 올리기")
    return 0


if __name__ == "__main__":
    sys.exit(main())
