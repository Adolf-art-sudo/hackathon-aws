#!/usr/bin/env bash
# Deploy Paisa Pakka: ingest secret -> CDK (backend + Amplify app) -> frontend build -> Amplify upload.
# Usage: scripts/deploy.sh            (needs: AWS CLI v2, node, python venv at .venv)
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash: keep /paisa-pakka/... as an SSM name, not a file path

PROFILE="${AWS_PROFILE:-haffi-dev}"
REGION="ap-southeast-2"
PARAM="/paisa-pakka/ingest-token"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AWS=(aws --profile "$PROFILE" --region "$REGION")

if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then PY="$ROOT/.venv/Scripts/python.exe"; export PATH="$ROOT/.venv/Scripts:$PATH"
else PY="$ROOT/.venv/bin/python"; export PATH="$ROOT/.venv/bin:$PATH"; fi

ACCOUNT="$("${AWS[@]}" sts get-caller-identity --query Account --output text)"
export CDK_DEFAULT_ACCOUNT="$ACCOUNT" CDK_DEFAULT_REGION="$REGION"
echo "==> Project account $ACCOUNT, Region $REGION"

# 1) Secrets: generated once, stored only in SSM (SecureString, standard tier = free). Never committed,
#    never printed. ensure_secret NAME PYTHON_EXPR
ensure_secret() {
  if ! "${AWS[@]}" ssm get-parameter --name "$1" >/dev/null 2>&1; then
    echo "==> Creating SSM SecureString $1"
    local VALUE; VALUE="$("$PY" -c "import secrets; print($2)")"
    "${AWS[@]}" ssm put-parameter --name "$1" --type SecureString --value="$VALUE" --no-overwrite >/dev/null
  fi
}
ensure_secret "$PARAM" "secrets.token_urlsafe(32)"                       # SMS ingest token
ensure_secret "/paisa-pakka/token-secret" "secrets.token_urlsafe(48)"    # HMAC key for login tokens
for U in owner bilal usman; do                                           # 6-digit login PINs
  ensure_secret "/paisa-pakka/pins/$U" "f'{secrets.randbelow(10**6):06d}'"
done

# 2) Backend tests must pass before deploying.
(cd "$ROOT/backend" && "$PY" -m pytest -q)

# 3) CDK bootstrap (once) + deploy.
cd "$ROOT/infra"
[ -d node_modules ] || npm ci --silent
if ! "${AWS[@]}" cloudformation describe-stacks --stack-name CDKToolkit >/dev/null 2>&1; then
  echo "==> CDK bootstrap (one-time)"
  npx cdk bootstrap "aws://$ACCOUNT/$REGION" --profile "$PROFILE"
fi
npx cdk deploy PaisaPakka --profile "$PROFILE" --require-approval never --outputs-file cdk.out/outputs.json

out() { "$PY" -c "import json,sys; print(json.load(open('cdk.out/outputs.json'))['PaisaPakka']['$1'])"; }
API_URL="$(out ApiUrl)"; APP_ID="$(out AmplifyAppId)"; WEB_URL="$(out WebUrl)"

# Seed/refresh users from the SSM PINs (stores PBKDF2 hashes only; PINs never leave SSM + this process).
USERS_TABLE="$(out UsersTable)"
(cd "$ROOT" && AWS_PROFILE="$PROFILE" AWS_REGION="$REGION" "$PY" scripts/seed_users.py "$USERS_TABLE")

# 4) Frontend build + manual Amplify deployment (zip upload, no repo connection).
cd "$ROOT/frontend"
[ -d node_modules ] || npm ci --silent
VITE_API_URL="$API_URL" npx vite build
rm -f "$ROOT/frontend/site.zip"
(cd dist && "$PY" -m zipfile -c ../site.zip $(ls -A))
JOB="$("${AWS[@]}" amplify create-deployment --app-id "$APP_ID" --branch-name main --output json)"
JOB_ID="$(echo "$JOB" | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["jobId"])')"
UPLOAD_URL="$(echo "$JOB" | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["zipUploadUrl"])')"
curl -sS -f -X PUT -H "Content-Type: application/zip" --data-binary @site.zip "$UPLOAD_URL" >/dev/null
"${AWS[@]}" amplify start-deployment --app-id "$APP_ID" --branch-name main --job-id "$JOB_ID" >/dev/null
for _ in $(seq 1 40); do
  STATUS="$("${AWS[@]}" amplify get-job --app-id "$APP_ID" --branch-name main --job-id "$JOB_ID" --query job.summary.status --output text)"
  [ "$STATUS" = "SUCCEED" ] || [ "$STATUS" = "FAILED" ] && break
  sleep 3
done
rm -f site.zip
echo "==> Amplify deployment: $STATUS"

# 5) Ingest URL for the phone forwarder goes to a git-ignored file, not the terminal.
mkdir -p "$ROOT/.secrets"
TOKEN="$("${AWS[@]}" ssm get-parameter --name "$PARAM" --with-decryption --query Parameter.Value --output text)"
echo "$API_URL/sms/ingest?token=$TOKEN" > "$ROOT/.secrets/ingest-url.txt"
unset TOKEN

echo "==> API:  $API_URL"
echo "==> Web:  $WEB_URL"
echo "==> Ingest URL (secret) saved in .secrets/ingest-url.txt"
echo "==> Login: owner $WEB_URL/login   helper $WEB_URL/helper   (PINs: SSM /paisa-pakka/pins/*)"
[ "$STATUS" = "SUCCEED" ]
