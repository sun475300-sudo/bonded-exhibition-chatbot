# 운영 안내서

서버를 켜고 끄고, 문제가 생겼을 때 되돌리는 방법입니다. 설치와 일상 관리는 [운영 매뉴얼](OPERATIONS.md)에 있습니다.

## 켜고 끄기

```bash
docker compose up -d            # 켜기
docker compose logs -f chatbot  # 로그 보기
docker compose down             # 끄기 (자료는 남음)
```

`docker compose down -v`는 쌓인 대화 기록과 자료까지 지우므로 쓰지 않습니다.

Docker 없이 실행하면 `gunicorn -c deploy/gunicorn_config.py web_server:app`을 씁니다. 로그는 기본으로 `/app/logs`에 쓰므로 다른 폴더라면 `GUNICORN_ACCESS_LOG`와 `GUNICORN_ERROR_LOG`를 지정합니다.

## 상태 확인

```bash
curl http://localhost:8080/api/health
```

`"status": "ok"`이고 `faq_count`가 55이면 정상입니다.

## 되돌리기

- **코드**: `git revert <커밋>`으로 되돌린 뒤 올립니다. 강제 푸시는 하지 않습니다.
- **Docker 이미지**: `bash deploy/rollback.sh`
- **자료**: `bash deploy/restore.sh <백업 파일>`

매일 02:00의 자동 백업은 `backups/`에 저장되며 `data/`의 자료와 DB만 담습니다. 오래된 백업은 자동으로 지우지 않으므로 디스크 용량을 확인합니다. `logs/`의 대화 기록까지 남기려면 `bash deploy/backup.sh`를 따로 실행합니다.

## 예약 작업과 Slack 알림

서버를 켜면 예약 작업도 함께 시작됩니다. 워커가 여러 개여도 하나에서만 실행되고, 그 워커가 끝나면 다른 워커가 이어받습니다.

| 작업 | 시각 |
|---|---|
| 알림 규칙 확인 | 매시 정각 |
| 백업 | 매일 02:00 |
| 법령 자료 변경 확인 | 매일 06:00 |
| FAQ 품질 확인 | 매일 09:00 |
| 주간 보고서 | 월요일 08:00 |
| 예약 작업 기록 정리 | 매월 1일 03:00 |

시각은 서버 시계 기준입니다. Docker 컨테이너는 기본이 UTC라서 02:00 백업은 한국 시간 11:00에 실행됩니다.

알림을 Slack으로 받으려면 Slack에서 수신 웹후크(Incoming Webhook) 주소를 만들어 `.env`의 `SLACK_WEBHOOK_URL`에 넣고 다시 시작합니다. 비워 두면 관리자 화면의 알림 센터에만 남고 밖으로 보내지 않습니다. 메시지에는 수치만 들어가며 사용자의 질문은 넣지 않습니다.

- 새로 생긴 알림만 보냅니다. 같은 종류의 알림이 읽지 않은 상태로 있으면 다시 만들지 않으므로, 확인한 알림은 읽음으로 바꿉니다.
- 전송에 실패하면 예약 작업 기록에 오류로 남고, 알림은 알림 센터에 남습니다.
- 답을 찾지 못한 질문의 비율은 예약 작업을 맡은 워커가 받은 질문만으로 계산합니다.
- 관리자 API로 작업 하나를 끄면 모든 워커에 적용되고, 다시 켤 때까지 재시작해도 유지됩니다.
- 예약 작업을 모두 끄려면 `CHATBOT_SCHEDULER=off`로 설정합니다.
- `docker-compose.production.yml`은 `.env`를 컨테이너로 넘기지 않으므로 `environment`에 두 항목을 직접 추가해야 합니다.

## FAQ 수정

관리자 화면에서 고친 FAQ는 `data/faq.json`에 저장되고, 모든 워커가 다음 요청부터 새 내용으로 답합니다. 재시작하지 않아도 됩니다.

- FAQ 후보를 승인하면 답변이 빈 초안으로 추가됩니다. 답변을 써서 저장하기 전까지 챗봇은 그 항목을 쓰지 않습니다.
- 서버가 켜진 동안 `data/faq.json`을 편집기로 직접 고치면 다른 수정과 겹칠 수 있으므로 관리자 화면에서 고칩니다.

## 오래된 대화 기록 정리

90일이 지난 기록을 지우고 파일 크기를 줄입니다. 지운 기록은 되살릴 수 없으므로 먼저 백업합니다.

```bash
python -c "from src.logger_db import ChatLogger; print(ChatLogger().rotate(retention_days=90))"
```

자동으로 실행되지 않습니다. 매월 1일의 `cleanup_old_logs`는 예약 작업 기록만 정리합니다.

## 자주 생기는 문제

| 증상 | 확인할 것 |
|---|---|
| 처음 몇 번의 질문만 느리다 | 벡터 검색을 설치했다면 첫 검색 때 모델을 불러옵니다. 정상입니다. |
| 로그에 `Vector search disabled until restart`가 있다 | 모델을 내려받지 못했습니다. 답변은 계속되지만 벡터 검색은 꺼집니다. 네트워크를 확인하고 다시 시작합니다. |
| AI 답변이 나오지 않는다 | `CHATBOT_LLM_API_KEY`가 필요합니다. `ANTHROPIC_API_KEY`만 넣으면 켜지지 않습니다. |
| 이용자가 많으면 `요청이 너무 많습니다`가 나온다 | nginx를 쓰면 `CHATBOT_TRUSTED_PROXIES`에 nginx 주소가 있어야 합니다. 없으면 모든 이용자를 한 사람으로 셉니다. Docker Compose에는 이미 들어 있고, 같은 서버에 직접 설치했다면 `127.0.0.1`을 넣습니다. |
| 메모리가 부족하다 | `GUNICORN_WORKERS`를 줄입니다. |
