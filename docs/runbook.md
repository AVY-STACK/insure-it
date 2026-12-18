# Insure-IT runbook: deploy, migrate, restore, rotate

Owner: DevOps (Nikhil). Region: **ap-south-1 only**. Nothing in this runbook has been run against AWS: it was written
in a workspace with no AWS access (DECISIONS D-002, D-005). Treat every command as unverified until the first dry run
in a non-production account, and record the result here.

Conventions: `NAME` is `<project>-<environment>` (default `insureit-production`). Run commands with an operator profile
for the target account. Never paste a secret into a ticket, chat or shell history: read secrets from Secrets Manager
into a variable only when a step says so.

```bash
export AWS_REGION=ap-south-1 AWS_DEFAULT_REGION=ap-south-1
export NAME=insureit-production
cd infra && export CLUSTER=$(terraform output -raw ecs_cluster)
export SUBNETS=$(terraform output -raw private_subnet_ids) OPS_SG=$(terraform output -raw ops_security_group_id)
```

## 1. First-time setup

1. **State backend (once per account).** `cd infra/bootstrap && terraform init && terraform apply`. It uses local state on
   purpose and creates the S3 state bucket (SSE-KMS, versioned, TLS-only) and the DynamoDB lock table. Copy the three
   outputs into `infra/backend.hcl` (see `backend.hcl.example`). Keep `infra/bootstrap/terraform.tfstate` safe.
2. **Inputs.** `cp infra/terraform.tfvars.example infra/terraform.tfvars` and fill section 1 inputs. Export OAuth client
   secrets as `TF_VAR_google_oauth_client_secret` / `TF_VAR_microsoft_oauth_client_secret` if used. Leave a client ID empty to
   switch that provider off.
3. **Plan and apply.** `cd infra && terraform init -backend-config=backend.hcl`, then
   `terraform plan -var initial_deploy=true -out tfplan`. Review. Save the human-readable plan to `docs/` (spec section 16):
   `terraform show -no-color tfplan > ../docs/terraform-plan.txt` (check it holds no secret values: sensitive values are
   masked, but read it). Apply: `terraform apply tfplan`. Services are created with zero tasks.
4. **Alert address.** Accept the SNS confirmation email sent to `alert_email`, otherwise no alarm reaches anyone.
5. **Mirror ClamAV into ECR** (tasks never pull from Docker Hub). From a machine that can reach both registries:
   `docker pull clamav/clamav:1.4 && docker tag clamav/clamav:1.4 <ecr_clamav_repo_url>:1.4 && aws ecr get-login-password | docker login --username AWS --password-stdin <registry> && docker push <ecr_clamav_repo_url>:1.4`.
   Pin by digest once the tech lead has reviewed the image.
6. **First images.** Run the deploy workflow (section 2) for the first time, or build and push by hand:
   `docker build -f api/Dockerfile --target api -t <registry>/$NAME-api:<sha> .` (same for `worker`). ECR tags are
   immutable: use the commit SHA.
7. **Register the first task definitions with the real tag** by running section 2 steps 3 and 4. The tasks created by
   Terraform point at the placeholder tag `initial`.
8. **Create database roles (one-off, because RDS has no superuser).**
   ```bash
   aws ecs run-task --cluster $CLUSTER --launch-type FARGATE --task-definition $NAME-bootstrap \
     --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$OPS_SG],assignPublicIP=DISABLED}"
   ```
   It connects as the RDS-managed master user, runs `api/db/bootstrap.sql` (creates `app_owner`, `app_user`, `app_worker`,
   `app_definer`), sets the three login passwords from their separate secrets, and grants `app_owner` the right to create
   objects. Check the log group `/$NAME/ops` for `bootstrap complete`. It is idempotent and is also how a rotated password
   is applied (section 5).
9. **Migrate** (section 3), then **seed the first Platform Admin**: run the `$NAME-seed` task the same way as bootstrap
   (it uses `platform_admin_email`; it runs `scripts/seed.py --name <platform_admin_name> --email <platform_admin_email>` as `app_user`, and e-mails the invite link, so production mail must work first (section 1 step 11)).
10. **Scale up.** `terraform apply -var initial_deploy=false` (or remove the override), then wait for `aws ecs wait services-stable`.
11. **SES.** New accounts are in the SES sandbox. Open an AWS Support request for production sending access in ap-south-1.
    DKIM, SPF, MAIL FROM and DMARC (`p=quarantine`) records are created by Terraform; check `aws sesv2 get-email-identity --email-identity <mail_domain>` shows `DkimAttributes.Status = SUCCESS`.
12. **Inbound mail (section 8.4).** Default is **off**. Whether SES email receiving exists in ap-south-1 is unconfirmed.
    Check the SES documentation "email receiving regions" list, and `aws ses describe-active-receipt-rule-set --region ap-south-1`.
    Only if ap-south-1 is supported: set `ses_inbound_enabled = true`, plan, apply, and send a test mail to
    `clm-<token>@<mail_domain>`. If it is not supported, leave it `false`, never use another region, and record "send-only,
    replies via connected mailbox" in DECISIONS.md. Enabling replaces the account's active receipt rule set.
13. **Smoke test.** `APP_URL=... API_URL=... infra/scripts/smoke.sh`.
14. **GitHub deploy role.** Set `github_repository` and apply. Then in GitHub, create environment `production` with required
    reviewers (the tech lead), and set the environment variables listed in section 2.

## 2. Deploy (routine)

Deploys are manual only. `.github/workflows/deploy.yml` runs on `workflow_dispatch`, from `main`, in the `production`
environment (approval required), for a commit that already has a green `ci` run. Nothing deploys on push.

Environment variables (from `terraform output`): `AWS_DEPLOY_ROLE_ARN` (`deploy_role_arn`), `ECS_CLUSTER`, `NAME_PREFIX`,
`PRIVATE_SUBNETS`, `OPS_SECURITY_GROUP`, `ECR_REGISTRY`, `WEB_BUCKET`, `CLOUDFRONT_DISTRIBUTION_ID`, `APP_URL`, `API_URL`.

Steps the workflow performs, in order (the same steps by hand with `infra/scripts/deploy.sh`):
1. Build `api` and `worker` images, tag with the commit SHA, push to ECR (scan on push is on).
2. Build the SPA with `VITE_API_BASE_URL` set to the API URL.
3. `deploy.sh migrate`: new `$NAME-migrate` task-definition revision with the new image, run once as `app_owner`, wait, fail on non-zero exit.
4. `deploy.sh services`: new revisions for `api` and `worker`, `update-service`, wait for stable. The deployment circuit
   breaker rolls back on failed health checks.
5. `deploy.sh web`: sync to the web bucket, `index.html` uncached, invalidate CloudFront.
6. `smoke.sh`: SPA, `/healthz`, `/readyz`, docs off, unauthenticated API refused, HSTS, HTTP redirect.

**Rollback.** Services: `aws ecs update-service --cluster $CLUSTER --service $NAME-api --task-definition <previous ARN>`.
SPA: re-run the workflow for the previous commit (S3 versioning also keeps old files). Database: migrations are
forward-only; roll back with a new migration, or restore (section 4).

## 3. Migrate

Migrations run only as `app_owner`, in a one-off task, never from a laptop and never as ad-hoc SQL (spec section 0 rule 5).
- Routine: part of the deploy workflow (step 3 above).
- By hand: register a revision with the wanted image (`deploy.sh migrate`) and read the log group `/$NAME/ops`, stream prefix `migrate`.
- The task needs `INSUREIT_ENV=production` and passes the production settings checks (TLS database URL, strong distinct
  secrets). It holds only the `app_owner` credential; the API task cannot read it.
- Large tables: follow the expand-then-contract pattern, create indexes concurrently, and take a manual RDS snapshot first:
  `aws rds create-db-snapshot --db-instance-identifier $NAME-db --db-snapshot-identifier $NAME-pre-<change>`.

## 4. Restore

RDS keeps automated backups for 35 days with point-in-time recovery. Deletion protection is on; the final snapshot is
`$NAME-db-final`.

**Database, point in time** (restores to a NEW instance, the original is untouched):
```bash
aws rds restore-db-instance-to-point-in-time --source-db-instance-identifier $NAME-db \
  --target-db-instance-identifier $NAME-db-restore --restore-time 2026-01-01T09:30:00Z \
  --db-subnet-group-name $NAME --vpc-security-group-ids <rds sg id> --no-publicly-accessible \
  --db-parameter-group-name <parameter group name>   # keeps rds.force_ssl on
```
Wait for `available`, then: verify with a read-only check from a one-off task (row counts, latest `audit_log` entry, RLS
still forced: every tenant table `relforcerowsecurity = true`). To switch the app over, either (a) import the restored
instance into Terraform and replace the old one, or (b) for a quick recovery update the `url` in the three database
secrets to the new endpoint and run `aws ecs update-service --force-new-deployment`. Prefer (a); (b) leaves Terraform
out of date and must be followed by a reconcile. Roles and passwords come back with the restore: no bootstrap needed.

**Files.** The files bucket is versioned. Restore a deleted or overwritten object by copying a previous version:
`aws s3api list-object-versions --bucket <files bucket> --prefix g/<group>/c/<company>/...` then
`aws s3api copy-object --copy-source "<bucket>/<key>?versionId=<id>" --bucket <bucket> --key <key>`.
Non-current versions are kept `file_noncurrent_retention_days` (default 90). Never restore anything under `quarantine/`.
Remember erasure requests: a restore can bring back anonymised personal data; re-apply the retention and withdrawal jobs after any restore.

**Quarterly restore test** (record date, result and time taken in a dated file under `docs/restore-tests/`):
1. Pick a restore time at least 24 hours ago. Restore to `$NAME-db-restore-test` as above.
2. From a one-off task in the ops security group, confirm connection with TLS, run `SELECT count(*)` on `policies`, `claims`,
   `documents`, and compare with the source; check `audit_log` latest timestamp is close to the restore time.
3. Restore three random objects from the files bucket by version and compare SHA-256 with `documents.sha256`.
4. Delete the test instance: `aws rds delete-db-instance --db-instance-identifier $NAME-db-restore-test --skip-final-snapshot` (the test instance is not protected).
5. File the record. A failed test is a P1 for DevOps and the tech lead.

## 5. Rotate

Rotate on a schedule (at least yearly, DB and signing secrets twice a year) and immediately on suspicion. Rotation is
manual by design (checkov skip CKV2_AWS_57 records this); a rotation Lambda would need rights over database roles.

**Database passwords** (`app_user`, `app_worker`, `app_owner`; one at a time):
1. `terraform apply -replace='random_password.db["app_user"]'`: creates a new password and a new secret version (also
   rewrites the `url` in the secret). Review the plan: only that password, its secret version and nothing else may change.
2. Immediately run the `$NAME-bootstrap` task: it sets the new password in the database. Running tasks keep working
   on open connections until their pool recycles, so do steps 2 and 3 back to back, off-peak.
3. `aws ecs update-service --force-new-deployment` for `api` (and `worker`). Existing connections finish; new tasks read the new secret.
4. Check `/readyz`, and the alarm board. For `app_owner`, run the migrate task once to prove it connects.

**RDS master password** is managed and rotated by RDS in Secrets Manager (every 7 days by default). Only the bootstrap task reads it.

**JWT and HMAC secrets.** Rotating the JWT secret signs everyone out (access tokens last 15 minutes, refresh tokens are
hashed rows and are not affected by the signing key). Rotating the HMAC secret breaks email-lookup columns: **do not rotate
HMAC** without a backend migration plan to re-compute `email_hmac`. For JWT: `terraform apply -replace=random_password.jwt`,
then force a new deployment of `api` and `worker`.

**KMS.** Both keys have automatic yearly rotation on; old key material stays available for decryption. The application
envelope key is `kms_app_key_arn`; never schedule key deletion without a re-encryption plan (deleted keys make every
company's personal data unreadable).

**OAuth client secrets (Google, Microsoft).** Create the new secret at the provider, set the new value in the shell
(`TF_VAR_...`), `terraform apply`, force a new deployment of `api` and `worker`, then delete the old provider secret.

**Customer mailbox credentials** are written by the application at run time under `$NAME/mailbox/*`; customers rotate
them in the app. To invalidate all: delete the secret versions and notify Company Admins (the worker raises "reconnect" notices).

**GitHub deploy access.** There are no stored AWS keys: the role is assumed through OIDC for the `production`
environment of one repository. To revoke, set `github_repository = ""` and apply.

## 6. Alarms and first response

All alarms go to `alert_email` through an encrypted SNS topic.

| Alarm | Meaning | First action |
|---|---|---|
| `*-alb-5xx-rate`, `*-api-unhealthy-targets`, `*-tasks-down` | Service unhealthy | ECS service events; previous task definition rollback (section 2) |
| `*-dlq-*` | A job failed five times | Read the DLQ message ID (the message holds IDs only), find the job in `/$NAME/worker` logs, fix, then redrive from the SQS console |
| `*-failed-signin-spike` | Many failed sign-ins in 5 minutes | Check WAF log group `aws-waf-logs-$NAME` for the source IPs; tighten the rate limit if needed |
| `*-error-spike` | Errors in api or worker logs | Logs of the affected group, correlate by `request_id` |
| `*-rds-cpu`, `*-rds-free-storage` | Database pressure | Performance Insights; storage auto-scales to `db_max_allocated_storage` |

Log groups hold structured, allow-listed fields only (no personal data) for `log_retention_days` (default 30). The adviser
has not confirmed that 30 days is enough (threat model U-9): confirm before go-live.

## 7. Data-residency checks

- `terraform state list | grep -v ap-south-1` is not enough: run `aws resourcegroupstaggingapi get-resources --region us-east-1`
  and confirm only the CloudFront certificate (`app.<root_domain>`) exists there.
- No cross-region replication on any bucket; RDS snapshots are not copied to another region.

## 8. Destroying

Deletion protection (RDS, ALB), S3 versioning and KMS deletion windows make `terraform destroy` deliberately hard. Do not
destroy production. For a non-production copy: set deletion protection off with a reviewed change, empty the versioned buckets, then destroy.
