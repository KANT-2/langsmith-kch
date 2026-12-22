"""``python -m voice_server`` — uvicorn으로 독립 음성 서버를 띄운다.

HF Spaces Docker는 7860 포트(VOICE_SERVER_PORT/PORT), GPU 서버는 원하는 포트를 준다.
접근 로그는 우리 구조화 JSON 미들웨어가 남기므로 uvicorn access_log는 끈다.
"""

from __future__ import annotations


def main() -> None:
    import uvicorn

    from .config import VoiceServerConfig
    from .logging_utils import configure_logging

    cfg = VoiceServerConfig.from_env()
    configure_logging(cfg.log_level)
    uvicorn.run(
        "voice_server.app:app",
        host=cfg.host,
        port=cfg.port,
        log_level=cfg.log_level.lower(),
        access_log=False,
    )


if __name__ == "__main__":
    main()
