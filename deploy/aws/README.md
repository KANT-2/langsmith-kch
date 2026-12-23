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

## 새 버전과 떼돈 목소리 올리기

`update.sh`가 모델 묶음(122MB, 풀면 약 160MB)을 받아 확인하고, 새 이미지를 만든 뒤 바꿔요. 켜지지 않으면 이전 버전으로 저절로 돌아가요. 바꿀 때 짧게 응답이 없어요. DB 데이터는 그대로예요.

```bash
sudo bash -c 'cd /opt/ttedon-src && git fetch -q origin && git show <SHA>:deploy/aws/update.sh > /root/update.sh && bash /root/update.sh <SHA>'
```

| 하고 싶은 것 | 명령 |
|---|---|
| 바로 전 버전으로 되돌리기 | `sudo bash /root/update.sh --back` |
| 새 버전은 두고 목소리만 끄기 | `sudo bash /root/update.sh --no-voice` |

메모리를 약 300MB 더 써요(개발 PC에서 잰 값). **이 서버(t3.small)에서는 아직 재지 않았어요.** 스크립트가 마지막에 합성 속도와 남은 메모리를 보여 줘요.

2026-12-23에 이 PC의 가상 서버(RC9 → 새 버전, CPU 2코어)에서 연습했어요: 정상 업데이트, 되돌리기, 켜지지 않는 버전의 자동 복구, 파일이 다르거나 디스크가 모자랄 때 멈춤, 목소리만 끄기, DB 데이터 유지. 작업 중 디스크를 최대 2.2GB 썼어요. https와 실제 서버는 포함하지 않았어요.

모델 묶음은 공개 릴리스 `voice-model-v1`에 있어야 해요. 만드는 법과 이용 조건: [CHARACTER_VOICES.md](../../docs/voice/CHARACTER_VOICES.md)

## 운영

```bash
sudo ttedon ps                      # 상태
sudo ttedon logs --tail 50 backend  # 기록
# 새 버전은 위의 update.sh로 올려요
```

**서버를 중지하지 마세요.** 중지했다가 켜면 IP가 바뀌어서 주소와 Vercel 설정을 다시 맞춰야 해요. 재부팅은 괜찮아요.
DB 백업은 없어요. 서버를 지우면 데이터도 사라져요.

첫 배포와 측정 기록: [DEPLOY_LOG_1222.md](DEPLOY_LOG_1222.md)
