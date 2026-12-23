#!/bin/bash
# Creates and deletes DevPilot on AWS. Run it in AWS CloudShell, signed in as an administrator.
#   ./devpilot.sh base          network, image store, deploy role, files, accounts (about $0.10 a month)
#   ./devpilot.sh user <email>  after "base": invites somebody to sign in (free)
#   ./devpilot.sh github-token  optional, before "up": lets DevPilot post its pull request reviews (free)
#   ./devpilot.sh langsmith-key optional, before "up": sends traces, with the submitted code, to LangSmith
#   ./devpilot.sh up            the running app (about $0.04 an hour)
#   ./devpilot.sh down          deletes the running app and its database. Uploads, reports and accounts stay.
#   ./devpilot.sh down-base     deletes the rest too
set -euo pipefail
cd "$(dirname "$0")"

VERSION=1.17.3
SHA256=c020da3e2b9e6ab1484119034bfe4233aa2b1669fc10e2455edded020ccd0510
# This account may only create things in its own region (AWS Settings > Project > Additional Info shows it).
# Bedrock is the exception, so the app still calls the models in us-east-1.
export AWS_REGION=ap-south-1 AWS_PAGER=""
export TF_VAR_region=$AWS_REGION
# CloudShell keeps only 1 GB in your home folder, and Terraform's AWS plugin nearly fills that.
TOOLS=/tmp/devpilot-tools
mkdir -p "$TOOLS/plugins"
export TF_PLUGIN_CACHE_DIR="$TOOLS/plugins" # both folders share one copy

if [ ! -x "$TOOLS/terraform" ]; then
  curl -fsSL -o "$TOOLS/terraform.zip" "https://releases.hashicorp.com/terraform/$VERSION/terraform_${VERSION}_linux_amd64.zip"
  echo "$SHA256  $TOOLS/terraform.zip" | sha256sum -c --quiet
  unzip -qo "$TOOLS/terraform.zip" terraform -d "$TOOLS"
fi

account=$(aws sts get-caller-identity --query Account --output text)
bucket="devpilot-tfstate-$account"

tf() { # tf <folder> <command...>
  local folder=$1; shift
  TF_DATA_DIR="$TOOLS/$folder" "$TOOLS/terraform" -chdir="$folder" "$@"
}
saved() { [ -n "$(aws ssm describe-parameters --parameter-filters "Key=Name,Values=/devpilot/$1" --query 'Parameters[].Name' --output text)" ]; }
init() { tf "$1" init -input=false -reconfigure -backend-config="bucket=$bucket" -backend-config="region=$AWS_REGION" >/dev/null; }

case "${1:-}" in
  base)
    # Terraform keeps its list of what it created here, so it survives when CloudShell is reset.
    if ! aws s3api head-bucket --bucket "$bucket" >/dev/null 2>&1; then
      aws s3api create-bucket --bucket "$bucket" \
        --create-bucket-configuration "LocationConstraint=$AWS_REGION" >/dev/null
      aws s3api put-bucket-versioning --bucket "$bucket" --versioning-configuration Status=Enabled
    fi
    init base
    tf base apply
    ;;
  user)
    # Cognito emails a temporary password. It asks for a new one at the first sign-in.
    init base
    aws cognito-idp admin-create-user --user-pool-id "$(tf base output -json user_pool | jq -r .id)" \
      --username "${2:?Usage: ./devpilot.sh user <email>}" --desired-delivery-mediums EMAIL \
      --user-attributes "Name=email,Value=$2" Name=email_verified,Value=true >/dev/null
    echo "Invited $2. The email comes from no-reply@verificationemail.com, so look in the spam folder too."
    ;;
  github-token)
    # Typed in without being shown. AWS keeps it encrypted, and "down" leaves it for the next "up".
    read -rsp "Paste the GitHub token, then press Enter: " token; echo
    answer=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $token" https://api.github.com/rate_limit) || true
    [ "$answer" = 200 ] || { echo "GitHub refused this token (answer $answer, ${#token} characters). Nothing was saved."; exit 1; }
    aws ssm put-parameter --name /devpilot/github-token --type SecureString --overwrite --value "$token" >/dev/null
    echo "Saved. The next ./devpilot.sh up uses it."
    ;;
  langsmith-key)
    read -rsp "Paste the LangSmith API key, then press Enter: " key; echo
    [ -n "$key" ] || { echo "That was empty. Nothing was saved."; exit 1; }
    aws ssm put-parameter --name /devpilot/langsmith-key --type SecureString --overwrite --value "$key" >/dev/null
    echo "Saved. The next ./devpilot.sh up uses it."
    ;;
  up)
    init base
    tf base output files_bucket >/dev/null 2>&1 || { echo "Run ./devpilot.sh base first: it has new parts."; exit 1; }
    for image in api sandbox; do
      aws ecr describe-images --repository-name "devpilot-$image" --image-ids imageTag=latest >/dev/null ||
        { echo "No $image image yet: run the Deploy workflow on GitHub first."; exit 1; }
    done
    if saved github-token; then
      export TF_VAR_github_token=true
    else
      echo "No GitHub token saved: DevPilot will review pull requests, but not post the reviews."
    fi
    if saved langsmith-key; then
      export TF_VAR_langsmith_key=true
    else
      echo "No LangSmith key saved: no traces are sent."
    fi
    init app
    tf app apply -var "state_bucket=$bucket"
    echo "Address: $(tf app output -raw url)"
    echo "Sign in: with the account from ./devpilot.sh user <email>"
    echo "Key for scripts: $(aws ssm get-parameter --name /devpilot/api-key --with-decryption --query Parameter.Value --output text)"
    ;;
  down)
    init app
    tf app destroy -var "state_bucket=$bucket"
    ;;
  down-base)
    init app
    if [ -n "$(tf app state list)" ]; then echo "The app still exists. Run ./devpilot.sh down first."; exit 1; fi
    init base
    for name in github-token langsmith-key; do
      aws ssm delete-parameter --name "/devpilot/$name" 2>/dev/null || true # there may be none
    done
    echo "This can take 20 minutes or more: AWS is slow to release the sandbox's network connection."
    tf base destroy
    echo "Only the bucket $bucket is left. Empty and delete it in the S3 console if you're done for good."
    ;;
  *) sed -n '2,9p' "$(basename "$0")"; exit 1 ;;
esac
