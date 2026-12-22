"""떼돈 백엔드 앱 패키지.

import할 때 레포 루트 ``.env``를 프로세스 환경변수로도 올린다
(``app.config.load_env_file``, override=False).
``Settings``가 읽지 않는 ``os.environ`` 직접 읽기 값(``VOICE_MODEL_CACHE``·``VOICE_VAD_BACKEND``·
``VOICE_OPENVOICE_*``·``TTEDON_PDF_FONT``·``PERSONAL_SKILL_ROOT``·SDK 별칭 등)이 ``.env``에
적은 대로 동작하도록 하는 최소 연결이다. `.env`가 없으면(CI 등) 아무 일도 하지 않는다.
"""

from app.config import load_env_file

load_env_file()
