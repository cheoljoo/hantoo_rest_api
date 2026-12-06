#!/bin/bash
# PSNCS의 hantoo_rest_api 작업본에서 DB·장부 파일을 이 저장소로 복사한다 (읽기 전용 접속, PSNCS는 수정하지 않음).
#
# - 접속 정보는 레포 루트 .env 의 PSNCS_HOST / PSNCS_ID / PSNCS_PASSWD / PSNCS_PORT 를 쓴다.
#   .env 가 없거나 이 키가 비어 있으면 에러로 끝난다. 비밀번호는 출력·명령행 인자에 쓰지 않는다(SSH_ASKPASS).
# - 원격 경로: $PSNCS_HANTOO_DIR (기본 code/hantoo_rest_api, 홈 기준)
# - 복사 대상은 모두 git 제외 파일이다. 로컬 data/reports.db 는 PSNCS 것으로 덮어쓴다(원본은 PSNCS).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

[ -s .env ] || { echo "오류: $ROOT/.env 가 없거나 비어 있습니다. PSNCS_HOST/PSNCS_ID/PSNCS_PASSWD/PSNCS_PORT 가 든 .env 를 먼저 두세요." >&2; exit 1; }
set -a; . ./.env >/dev/null 2>&1; set +a
for k in PSNCS_HOST PSNCS_ID PSNCS_PASSWD; do
  [ -n "${!k:-}" ] || { echo "오류: .env 에 $k 값이 없습니다." >&2; exit 1; }
done

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
printf '#!/bin/sh\nprintf "%%s\\n" "$PSNCS_PASSWD"\n' > "$TMP/askpass"
chmod 700 "$TMP/askpass"

REMOTE_DIR=${PSNCS_HANTOO_DIR:-code/hantoo_rest_api}
FILES="data/reports.db deposit_snapshots.csv mirae.csv transactions.yaml daily.log snapshot.log"
SSH_ASKPASS="$TMP/askpass" SSH_ASKPASS_REQUIRE=force timeout 120 \
  ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new -o NumberOfPasswordPrompts=1 \
      -p "${PSNCS_PORT:-22}" "$PSNCS_ID@$PSNCS_HOST" \
      "cd ~/$REMOTE_DIR && tar czf - \$(ls -d $FILES 2>/dev/null)" > "$TMP/a.tgz"
mkdir "$TMP/x"
tar xzf "$TMP/a.tgz" -C "$TMP/x"
[ -s "$TMP/x/data/reports.db" ] || { echo "오류: PSNCS에서 data/reports.db 를 받지 못했습니다." >&2; exit 1; }

(cd "$TMP/x" && find . -type f -printf '%P\n') | while read -r f; do
  mkdir -p "$(dirname "$f")"
  cp -p "$TMP/x/$f" "$f.new" && mv "$f.new" "$f"
  case "$f" in *.log) ;; *) chmod 600 "$f" ;; esac
  echo "복사: $f ($(stat -c %s "$f") bytes)"
done
