# Least privilege per task. Every task definition has its own execution role (what ECS may fetch to start the task)
# and, where the code calls AWS, its own task role (what the code may do). Resources are named ARNs.
# Remaining wildcards are listed in the checkov skips with the reason.

locals {
  cluster_name    = local.name
  cluster_arn     = "arn:aws:ecs:ap-south-1:${local.account_id}:cluster/${local.name}"
  files_arn       = "arn:aws:s3:::${local.files_bucket_name}"
  jobs_queue_arn  = "arn:aws:sqs:ap-south-1:${local.account_id}:${local.name}-jobs"
  mail_queue_arn  = "arn:aws:sqs:ap-south-1:${local.account_id}:${local.name}-mail-events"
  in_queue_arn    = "arn:aws:sqs:ap-south-1:${local.account_id}:${local.name}-inbound-mail"
  mailbox_secrets = "arn:aws:secretsmanager:ap-south-1:${local.account_id}:secret:${local.mailbox_secret_path}/*"

  # Secrets each execution role may read so ECS can inject them. app_owner is readable by migrate only.
  oauth_secret_arns = concat(
    local.google_enabled ? [aws_secretsmanager_secret.google[0].arn] : [],
    local.microsoft_enabled ? [aws_secretsmanager_secret.microsoft[0].arn] : [],
  )

  exec_roles = {
    api = {
      log_group = "api"
      repo      = "api"
      secrets   = concat([aws_secretsmanager_secret.db["app_user"].arn, aws_secretsmanager_secret.signing.arn], local.oauth_secret_arns)
    }
    worker = {
      log_group = "worker"
      repo      = "worker"
      secrets   = concat([aws_secretsmanager_secret.db["app_worker"].arn, aws_secretsmanager_secret.signing.arn], local.oauth_secret_arns)
    }
    clamav = {
      log_group = "clamav"
      repo      = "clamav"
      secrets   = []
    }
    migrate = {
      log_group = "ops"
      repo      = "api"
      secrets   = [aws_secretsmanager_secret.db["app_owner"].arn, aws_secretsmanager_secret.signing.arn]
    }
    bootstrap = {
      log_group = "ops"
      repo      = "api"
      secrets   = [for s in aws_secretsmanager_secret.db : s.arn] # master credential is added below
    }
    seed = {
      log_group = "ops"
      repo      = "api"
      secrets   = [aws_secretsmanager_secret.db["app_user"].arn, aws_secretsmanager_secret.signing.arn]
    }
  }
}

data "aws_iam_policy_document" "ecs_tasks_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

# ---- Execution roles ------------------------------------------------------------------------------------------------------

resource "aws_iam_role" "exec" {
  for_each           = local.exec_roles
  name               = "${local.name}-${each.key}-exec"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_trust.json
}

data "aws_iam_policy_document" "exec" {
  #checkov:skip=CKV_AWS_111:ecr:GetAuthorizationToken does not support resource-level permissions; every other statement names ARNs.
  #checkov:skip=CKV_AWS_356:Same reason: GetAuthorizationToken only accepts "*".
  for_each = local.exec_roles

  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid       = "PullOwnImage"
    actions   = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"]
    resources = [aws_ecr_repository.app[each.value.repo].arn]
  }

  statement {
    sid       = "WriteOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.app[each.value.log_group].arn}:log-stream:*"]
  }

  dynamic "statement" {
    for_each = each.key == "bootstrap" ? [1] : []
    content {
      sid       = "ReadRdsMasterCredential"
      actions   = ["secretsmanager:GetSecretValue"]
      resources = [aws_db_instance.main.master_user_secret[0].secret_arn]
    }
  }

  dynamic "statement" {
    for_each = length(each.value.secrets) > 0 ? [1] : []
    content {
      sid       = "ReadOwnSecrets"
      actions   = ["secretsmanager:GetSecretValue"]
      resources = each.value.secrets
    }
  }

  dynamic "statement" {
    for_each = length(each.value.secrets) > 0 ? [1] : []
    content {
      sid       = "DecryptSecrets"
      actions   = ["kms:Decrypt"]
      resources = [aws_kms_key.data.arn]
      condition {
        test     = "StringEquals"
        variable = "kms:ViaService"
        values   = ["secretsmanager.ap-south-1.amazonaws.com"]
      }
    }
  }
}

resource "aws_iam_role_policy" "exec" {
  for_each = local.exec_roles
  name     = "start-task"
  role     = aws_iam_role.exec[each.key].id
  policy   = data.aws_iam_policy_document.exec[each.key].json
}

# ---- Task roles ---------------------------------------------------------------------------------------------------------------

resource "aws_iam_role" "task" {
  for_each           = toset(["api", "worker", "seed"])
  name               = "${local.name}-${each.key}-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_trust.json
}

data "aws_iam_policy_document" "task_api" {
  statement {
    sid       = "PresignUploadsToQuarantine"
    actions   = ["s3:PutObject", "s3:AbortMultipartUpload"]
    resources = ["${local.files_arn}/quarantine/*"]
  }

  # The API never signs a GET for quarantine/ (threat model F-2).
  statement {
    sid       = "PresignDownloadsOfCleanFiles"
    actions   = ["s3:GetObject"]
    resources = ["${local.files_arn}/g/*", "${local.files_arn}/shared/templates/*"]
  }

  statement {
    sid       = "ReadinessCheck"
    actions   = ["s3:ListBucket"]
    resources = [local.files_arn]
  }

  statement {
    sid       = "QueueJobs"
    actions   = ["sqs:SendMessage", "sqs:GetQueueAttributes"]
    resources = [local.jobs_queue_arn]
  }

  statement {
    sid       = "CreateAndReplaceMailboxSecrets"
    actions   = ["secretsmanager:CreateSecret", "secretsmanager:PutSecretValue", "secretsmanager:TagResource"]
    resources = [local.mailbox_secrets]
  }

  statement {
    sid       = "UseDataKey"
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [aws_kms_key.data.arn]
  }

  statement {
    sid       = "UseEnvelopeKey"
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [aws_kms_key.app.arn]
  }
}

data "aws_iam_policy_document" "task_worker" {
  statement {
    sid       = "ScanQuarantine"
    actions   = ["s3:GetObject", "s3:GetObjectVersion", "s3:DeleteObject", "s3:DeleteObjectVersion"]
    resources = ["${local.files_arn}/quarantine/*"]
  }

  statement {
    sid       = "WriteCleanFiles"
    actions   = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject", "s3:DeleteObjectVersion"]
    resources = ["${local.files_arn}/g/*", "${local.files_arn}/shared/templates/*"]
  }

  statement {
    sid       = "ListForVersionedDelete"
    actions   = ["s3:ListBucket", "s3:ListBucketVersions"]
    resources = [local.files_arn]
  }

  statement {
    sid       = "ConsumeJobs"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:SendMessage", "sqs:GetQueueAttributes"]
    resources = [local.jobs_queue_arn]
  }

  statement {
    sid       = "ConsumeMailEvents"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes"]
    resources = [local.mail_queue_arn]
  }

  dynamic "statement" {
    for_each = var.ses_inbound_enabled ? [1] : []
    content {
      sid       = "ConsumeInboundMail"
      actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes"]
      resources = [local.in_queue_arn]
    }
  }

  dynamic "statement" {
    for_each = var.ses_inbound_enabled ? [1] : []
    content {
      sid       = "ReadInboundMail"
      actions   = ["s3:GetObject", "s3:DeleteObject"]
      resources = ["arn:aws:s3:::${local.inbound_bucket_name}/inbound/*"]
    }
  }

  statement {
    sid       = "SendMailFromOurDomain"
    actions   = ["ses:SendEmail", "ses:SendRawEmail"]
    resources = ["arn:aws:ses:ap-south-1:${local.account_id}:identity/${var.mail_domain}", "arn:aws:ses:ap-south-1:${local.account_id}:configuration-set/${local.name}"]
    condition {
      test     = "StringLike"
      variable = "ses:FromAddress"
      values   = ["*@${var.mail_domain}"]
    }
  }

  statement {
    sid       = "ReadAndRefreshMailboxSecrets"
    actions   = ["secretsmanager:GetSecretValue", "secretsmanager:PutSecretValue", "secretsmanager:DescribeSecret"]
    resources = [local.mailbox_secrets]
  }

  statement {
    sid       = "UseDataKey"
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [aws_kms_key.data.arn]
  }

  statement {
    sid       = "UseEnvelopeKey"
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [aws_kms_key.app.arn]
  }
}

data "aws_iam_policy_document" "task_seed" {
  statement {
    sid       = "UseEnvelopeKey"
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [aws_kms_key.app.arn]
  }
}

resource "aws_iam_role_policy" "task" {
  for_each = {
    api    = data.aws_iam_policy_document.task_api.json
    worker = data.aws_iam_policy_document.task_worker.json
    seed   = data.aws_iam_policy_document.task_seed.json
  }
  name   = "runtime"
  role   = aws_iam_role.task[each.key].id
  policy = each.value
}

# ---- GitHub Actions deploy role (OIDC, no stored keys) ------------------------------------------------------------------

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.github_repository != "" && var.create_github_oidc_provider ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.github_repository != "" && !var.create_github_oidc_provider ? 1 : 0
  url   = "https://token.actions.githubusercontent.com"
}

locals {
  github_oidc_arn = var.github_repository == "" ? "" : (
    var.create_github_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : data.aws_iam_openid_connect_provider.github[0].arn
  )
}

data "aws_iam_policy_document" "deploy_trust" {
  count = var.github_repository == "" ? 0 : 1
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repository}:environment:${var.github_environment}"]
    }
  }
}

resource "aws_iam_role" "deploy" {
  count                = var.github_repository == "" ? 0 : 1
  name                 = "${local.name}-github-deploy"
  assume_role_policy   = data.aws_iam_policy_document.deploy_trust[0].json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "deploy" {
  #checkov:skip=CKV_AWS_111:ecr:GetAuthorizationToken and ecs:Register/DescribeTaskDefinition do not support resource-level permissions.
  #checkov:skip=CKV_AWS_356:Same reason; all other statements name ARNs.
  count = var.github_repository == "" ? 0 : 1

  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid = "PushImages"
    actions = [
      "ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer",
    ]
    resources = [aws_ecr_repository.app["api"].arn, aws_ecr_repository.app["worker"].arn]
  }

  statement {
    sid       = "TaskDefinitions"
    actions   = ["ecs:RegisterTaskDefinition", "ecs:DescribeTaskDefinition"]
    resources = ["*"]
  }

  statement {
    sid       = "RunMigrationTask"
    actions   = ["ecs:RunTask"]
    resources = ["arn:aws:ecs:ap-south-1:${local.account_id}:task-definition/${local.name}-migrate:*"]
    condition {
      test     = "ArnEquals"
      variable = "ecs:cluster"
      values   = [local.cluster_arn]
    }
  }

  statement {
    sid       = "WatchTasks"
    actions   = ["ecs:DescribeTasks", "ecs:StopTask"]
    resources = ["arn:aws:ecs:ap-south-1:${local.account_id}:task/${local.name}/*"]
  }

  statement {
    sid     = "DeployServices"
    actions = ["ecs:UpdateService", "ecs:DescribeServices"]
    resources = [
      "arn:aws:ecs:ap-south-1:${local.account_id}:service/${local.name}/${local.name}-api",
      "arn:aws:ecs:ap-south-1:${local.account_id}:service/${local.name}/${local.name}-worker",
    ]
  }

  statement {
    sid       = "PassTaskRoles"
    actions   = ["iam:PassRole"]
    resources = concat([for k in ["api", "worker", "migrate", "bootstrap", "seed"] : aws_iam_role.exec[k].arn], [for k in ["api", "worker", "seed"] : aws_iam_role.task[k].arn])
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs-tasks.amazonaws.com"]
    }
  }

  statement {
    sid       = "ReadMigrationLogs"
    actions   = ["logs:GetLogEvents"]
    resources = ["${aws_cloudwatch_log_group.app["ops"].arn}:log-stream:*"]
  }

  statement {
    sid       = "PublishSpa"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["arn:aws:s3:::${local.web_bucket_name}/*"]
  }

  statement {
    sid       = "ListSpaBucket"
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${local.web_bucket_name}"]
  }

  statement {
    sid       = "InvalidateCdn"
    actions   = ["cloudfront:CreateInvalidation"]
    resources = [aws_cloudfront_distribution.spa.arn]
  }
}

resource "aws_iam_role_policy" "deploy" {
  count  = var.github_repository == "" ? 0 : 1
  name   = "deploy"
  role   = aws_iam_role.deploy[0].id
  policy = data.aws_iam_policy_document.deploy[0].json
}
