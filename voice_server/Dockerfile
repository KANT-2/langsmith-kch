# 떼돈 v1.5 독립 음성 서버 — HF Spaces(Docker) · GPU 서버 겸용
#
# 빌드(저장소 루트에서):
#   CPU  : docker build -f voice_server/Dockerfile -t ttedon-voice:cpu voice_server
#   CUDA : docker build -f voice_server/Dockerfile --build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cu124 \
#            -t ttedon-voice:cuda voice_server
#   OpenVoice V2 포함: --build-arg INSTALL_OPENVOICE=1  (체크포인트는 런타임에 /data/openvoice에 내려받는다)
#
# 런타임 비밀은 이미지에 넣지 않는다:  -e VOICE_SERVER_TOKEN=<토큰> (HF Spaces Secrets / GPU 서버 env)
# HF Spaces Docker는 7860 포트를 열어야 한다(VOICE_SERVER_PORT 기본 7860).
# ※ 이 컨테이너 샌드박스에는 Docker 데몬이 없어 실제 `docker build`는 실행하지 못했다(보고서 BLOCKED).
FROM python:3.12-slim AS base

ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu
ARG INSTALL_OPENVOICE=0
ARG MELOTTS_COMMIT=209145371cff8fc3bd60d7be902ea69cbdb7965a
ARG OPENVOICE_COMMIT=74a1d147b17a8c3092dd5430504bd83ef6c7eb23

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# git: MeloTTS/OpenVoice git 설치 · ffmpeg: OpenVoice 기준 음성 디코딩 · libsndfile1: soundfile
# build-essential: mecab-python3 등 소스 빌드
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ffmpeg libsndfile1 build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-openvoice.txt /app/

RUN python -m pip install --upgrade pip \
    && pip install --extra-index-url "${TORCH_INDEX_URL}" -r /app/requirements.txt \
    && pip install --no-deps "git+https://github.com/myshell-ai/MeloTTS.git@${MELOTTS_COMMIT}" \
    && if [ "${INSTALL_OPENVOICE}" = "1" ]; then \
         pip install --no-deps "git+https://github.com/myshell-ai/OpenVoice.git@${OPENVOICE_COMMIT}" \
         && pip install -r /app/requirements-openvoice.txt; \
       fi \
    && python -c "import fastapi, faster_whisper, silero_vad, torch; print('voice_server deps ok')"

# 비루트 사용자(uid 1000). 모델 캐시·기준 음성은 /data 볼륨에만 쓴다.
RUN useradd --create-home --uid 1000 --shell /usr/sbin/nologin voice \
    && mkdir -p /data/hf /data/melo /data/openvoice /data/references /data/cache \
    && chown -R voice:voice /data /app

COPY --chown=voice:voice . /app/voice_server

# 모델 캐시 볼륨: HF_HOME · MELO_CACHE_DIR · OPENVOICE_CACHE_DIR
ENV HF_HOME=/data/hf \
    MELO_CACHE_DIR=/data/melo \
    OPENVOICE_CACHE_DIR=/data/openvoice \
    VOICE_REFERENCE_DIR=/data/references \
    VOICE_SERVER_CACHE_DIR=/data/cache \
    VOICE_SERVER_HOST=0.0.0.0 \
    VOICE_SERVER_PORT=7860 \
    VOICE_SERVER_DEVICE=auto \
    PRELOAD_MODELS=all \
    OPENVOICE_ENABLED=auto \
    VOICE_PROFILE_DEFAULT=calm \
    VOICE_SERVER_MAX_CONCURRENCY=1 \
    VOICE_SERVER_MAX_QUEUE=8 \
    VOICE_SERVER_REQUEST_TIMEOUT_S=120 \
    OMP_NUM_THREADS=2 \
    MKL_NUM_THREADS=2

USER voice
EXPOSE 7860
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health/live' % os.environ.get('VOICE_SERVER_PORT','7860'), timeout=3)"

# uvicorn은 lifespan에서 PRELOAD_MODELS를 백그라운드로 불러온다 → /health/live는 즉시, /health/ready는
# 로딩 전까지 503 warming_up. 로딩 후 /health/ready가 200 ready(또는 실패 시 degraded)를 돌려준다.
CMD ["python", "-m", "voice_server"]
