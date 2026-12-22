# AWS 배포 (서버 한 대)

화면은 Vercel, 백엔드와 DB는 AWS EC2 한 대에서 돌려요. 비밀값은 이 저장소에 없어요. 서버의 `/opt/ttedon/.env`에만 있어요.

```
브라우저 → Vercel(화면, /api를 백엔드로 넘김) → Caddy(https) → 백엔드 → Postgres
```

- 서버: 서울 리전, `t3.small`(2 vCPU, 2 GB), Ubuntu 26.04, 디스크 20 GB
- https 주소: 서버 공인 IP로 만든 `<IP를 -로 이은 값>.sslip.io`. 도메인을 사지 않아도 돼요
- 열린 포트: 80·443은 전체, 22는 AWS 콘솔 터미널(EC2 Instance Connect)만. DB 포트는 열지 않아요
- `/api/internal/*`은 바깥에서 부르면 404예요

## 새 서버 만들기

EC2를 만들 때 사용자 데이터에 넣어요. `<SHA>`는 배포할 커밋이에요.

```bash
#!/bin/bash
export HOME=/root
export WEB_ORIGIN=https://<화면 주소>
git clone https://github.com/KANT-2/langsmith-kch /opt/ttedon-src
cd /opt/ttedon-src && git checkout <SHA>
bash deploy/aws/setup.sh > /var/log/ttedon-setup.log 2>&1
```

5~10분 뒤 AWS 콘솔의 [연결] 터미널에서 키를 직접 입력해요. 입력값은 화면에 안 보여요.

```bash
sudo ttedon-keys
```

## 화면(Vercel)

운영 환경변수 두 개를 넣고 다시 배포해요. 빌드할 때 읽는 값이라 바꾸면 매번 다시 배포해야 해요.

| 변수 | 값 |
|---|---|
| `BACKEND_ORIGIN` | `https://<IP를 -로 이은 값>.sslip.io` |
| `NEXT_PUBLIC_API_URL` | `/` |

Google 로그인은 Google Cloud Console의 승인된 리디렉션 URI에 아래 두 개가 있어야 돼요.

- `<화면 주소>/api/auth/google/callback`
- `<화면 주소>/api/connectors/google/callback`

## 떼돈 목소리 켜기 (선택)

모델 묶음(약 160MB)을 서버 폴더에 두면 다음 시작부터 떼돈 목소리 4종을 써요. 비용은 없고 메모리를 약 300MB 더 써요(개발 PC에서 잰 값).
**이 서버(t3.small)에서는 아직 재지 않았어요.** 켠 뒤 `free -m`과 `scripts/voice_latency_check.py`로 확인하고, 느리거나 메모리가 모자라면 폴더를 비우고 다시 시작하면 원래대로 돌아가요.

```bash
sudo mkdir -p /opt/ttedon/voice/character
# 개발 PC에서 만든 묶음을 이 폴더에 옮긴 뒤 (만드는 법: docs/voice/CHARACTER_VOICES.md)
cd /opt/ttedon/voice/character && python3 -c "import json,hashlib as h;d=json.load(open('SHA256.json'));print([k for k,v in d.items() if h.sha256(open(k,'rb').read()).hexdigest()!=v] or 'OK')"
sudo ttedon up -d backend
curl -s https://<API 주소>/api/voice/capabilities | head -c 200   # provider.name이 pocket이면 켜진 거예요
```

## 운영

```bash
sudo ttedon ps                      # 상태
sudo ttedon logs --tail 50 backend  # 기록
cd /opt/ttedon-src && sudo git fetch && sudo git checkout <SHA> && sudo ttedon up -d --build   # 새 버전
```

**서버를 중지하지 마세요.** 중지했다가 켜면 IP가 바뀌어서 주소와 Vercel 설정을 다시 맞춰야 해요. 재부팅은 괜찮아요.
DB 백업은 없어요. 서버를 지우면 데이터도 사라져요.

첫 배포와 측정 기록: [DEPLOY_LOG_1222.md](DEPLOY_LOG_1222.md)
