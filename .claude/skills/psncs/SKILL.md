---
name: psncs
description: PSNCS 서버의 hantoo 작업본에서 일일 리포트 DB(data/reports.db)와 장부 파일을 이 PC로 복사한다. "psncs", "/psncs", "PSNCS 데이터 받아줘", "PSNCS 최신 DB로 갱신" 요청에 쓴다. 이 프로젝트(hantoo_rest_api) 전용이다.
---

# /psncs — PSNCS 데이터 받아오기

PSNCS(`psncs.iptime.org`)의 `~/code/hantoo_rest_api`가 최신 자료의 원본이다(cron이 02:00에 `data/reports.db`를 갱신).
이 스킬은 그 파일들을 이 저장소로 복사하는 데까지만 한다. PSNCS는 읽기만 하고 수정하지 않는다.

## 절차 (저장소 루트에서)

1. **`.env` 확인**: `.env`가 없거나 비어 있으면 **에러로 끝낸다**. `PSNCS_HOST`/`PSNCS_ID`/`PSNCS_PASSWD`(+`PSNCS_PORT`)가
   든 `.env`를 두라고 사용자에게 알린다. 값은 출력하지 않는다.
2. **복사**: `bash scripts/psncs_pull.sh`
   - `data/reports.db`, `deposit_snapshots.csv`, `mirae.csv`, `transactions.yaml`, `daily.log`, `snapshot.log`를 가져온다.
   - 로컬 `data/reports.db`는 PSNCS 것으로 덮어쓴다. 모두 git 제외 파일이다.
   - 접속 실패·`.env` 키 누락이면 스크립트가 오류 메시지와 함께 끝난다. 그대로 사용자에게 전하고 멈춘다.
3. **보고**: 복사한 파일과 크기, 최신 리포트 날짜(`uv run --all-packages python -m hantoo_rest_api.daily_diff`로 총자산과 변동 이유)를 알린다.

## 주의
- 비밀번호·토큰은 대화·로그·명령행에 쓰지 않는다. `scripts/psncs_pull.sh`는 SSH_ASKPASS로만 쓴다.
- Python은 `uv`로 실행한다.
