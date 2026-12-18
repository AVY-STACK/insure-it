#!/usr/bin/env bash
# Deploy steps used by .github/workflows/deploy.yml and docs/runbook.md. Needs AWS credentials in the
# environment (OIDC role in CI), aws CLI v2 and jq. Never prints secrets.
# Required env: AWS_REGION ECS_CLUSTER NAME_PREFIX SHA ECR_REGISTRY
#   migrate:  PRIVATE_SUBNETS (comma separated) OPS_SECURITY_GROUP
#   web:      WEB_BUCKET CLOUDFRONT_DISTRIBUTION_ID
set -euo pipefail
[ "${AWS_REGION:-}" = "ap-south-1" ] || { echo "AWS_REGION must be ap-south-1" >&2; exit 1; }

register_with_image() { # family image -> prints new task definition ARN
  local family=$1 image=$2
  aws ecs describe-task-definition --task-definition "$family" --query taskDefinition --output json |
    jq --arg image "$image" '
      del(.taskDefinitionArn,.revision,.status,.requiresAttributes,.compatibilities,.registeredAt,.registeredBy)
      | .containerDefinitions |= map(.image = $image)' > "/tmp/${family}.json"
  aws ecs register-task-definition --cli-input-json "file:///tmp/${family}.json" \
    --query taskDefinition.taskDefinitionArn --output text
}

migrate() {
  local td arn code
  td=$(register_with_image "$NAME_PREFIX-migrate" "$ECR_REGISTRY/$NAME_PREFIX-api:$SHA")
  arn=$(aws ecs run-task --cluster "$ECS_CLUSTER" --launch-type FARGATE --task-definition "$td" \
    --network-configuration "awsvpcConfiguration={subnets=[${PRIVATE_SUBNETS}],securityGroups=[${OPS_SECURITY_GROUP}],assignPublicIp=DISABLED}" \
    --query 'tasks[0].taskArn' --output text)
  echo "migration task started: ${arn##*/}"
  aws ecs wait tasks-stopped --cluster "$ECS_CLUSTER" --tasks "$arn"
  code=$(aws ecs describe-tasks --cluster "$ECS_CLUSTER" --tasks "$arn" --query 'tasks[0].containers[0].exitCode' --output text)
  [ "$code" = "0" ] || { echo "migration failed with exit code $code (see log group /$NAME_PREFIX/ops)" >&2; exit 1; }
}

services() {
  local svc td
  for svc in api worker; do
    td=$(register_with_image "$NAME_PREFIX-$svc" "$ECR_REGISTRY/$NAME_PREFIX-$svc:$SHA")
    aws ecs update-service --cluster "$ECS_CLUSTER" --service "$NAME_PREFIX-$svc" --task-definition "$td" >/dev/null
  done
  # One-off tasks run by an operator (runbook): keep their latest revision on the deployed image.
  for svc in bootstrap seed; do
    register_with_image "$NAME_PREFIX-$svc" "$ECR_REGISTRY/$NAME_PREFIX-api:$SHA" >/dev/null
  done
  aws ecs wait services-stable --cluster "$ECS_CLUSTER" --services "$NAME_PREFIX-api" "$NAME_PREFIX-worker"
}

web() {
  aws s3 sync web/dist "s3://${WEB_BUCKET}/" --delete --exclude index.html \
    --cache-control "public,max-age=31536000,immutable"
  aws s3 cp web/dist/index.html "s3://${WEB_BUCKET}/index.html" --cache-control "no-cache"
  aws cloudfront create-invalidation --distribution-id "$CLOUDFRONT_DISTRIBUTION_ID" --paths "/*" >/dev/null
}

case "${1:-}" in
  migrate) migrate ;;
  services) services ;;
  web) web ;;
  *) echo "usage: $0 migrate|services|web" >&2; exit 2 ;;
esac
