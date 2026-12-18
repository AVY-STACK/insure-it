# EventBridge Scheduler puts one small job message on the jobs queue. The worker fans out per company (threat model
# W-1, W-2); the message holds a job name only. Times are IST.

locals {
  schedules = {
    reminders-daily = { expression = "cron(0 7 * * ? *)", job = "reminders.daily" }
    retention-daily = { expression = "cron(30 2 * * ? *)", job = "retention.daily" }
    stale-data      = { expression = "cron(0 6 * * ? *)", job = "data.stale_check" }
    token-refresh   = { expression = "rate(30 minutes)", job = "mailbox.refresh_tokens" }
    upload-monthly  = { expression = "cron(0 9 3 * ? *)", job = "reminders.monthly_upload" }
  }
}

resource "aws_scheduler_schedule_group" "main" {
  name = local.name
}

data "aws_iam_policy_document" "scheduler_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${local.name}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_trust.json
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    sid       = "SendJobs"
    actions   = ["sqs:SendMessage"]
    resources = [module.q_jobs.arn, module.q_jobs.dlq_arn]
  }
  statement {
    sid       = "EncryptMessages"
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [aws_kms_key.data.arn]
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "send-jobs"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}

resource "aws_scheduler_schedule" "jobs" {
  for_each                     = local.schedules
  name                         = "${local.name}-${each.key}"
  group_name                   = aws_scheduler_schedule_group.main.name
  schedule_expression          = each.value.expression
  schedule_expression_timezone = "Asia/Kolkata"
  kms_key_arn                  = aws_kms_key.data.arn

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = module.q_jobs.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ job = each.value.job })

    retry_policy {
      maximum_retry_attempts       = 3
      maximum_event_age_in_seconds = 3600
    }
    dead_letter_config {
      arn = module.q_jobs.dlq_arn
    }
  }
}
