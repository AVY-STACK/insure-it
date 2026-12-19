module "q_jobs" {
  source                     = "./modules/queue"
  name                       = "${local.name}-jobs"
  kms_key_arn                = aws_kms_key.data.arn
  visibility_timeout_seconds = 300
}

data "aws_iam_policy_document" "q_mail_events_senders" {
  statement {
    sid       = "SesEventsViaSns"
    actions   = ["sqs:SendMessage"]
    resources = ["arn:aws:sqs:ap-south-1:${local.account_id}:${local.name}-mail-events"]
    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_sns_topic.ses_events.arn]
    }
  }
}

module "q_mail_events" {
  source                     = "./modules/queue"
  name                       = "${local.name}-mail-events"
  kms_key_arn                = aws_kms_key.data.arn
  visibility_timeout_seconds = 60
  extra_policy_json          = data.aws_iam_policy_document.q_mail_events_senders.json
}

data "aws_iam_policy_document" "q_inbound_senders" {
  count = var.ses_inbound_enabled ? 1 : 0
  statement {
    sid       = "S3Notifications"
    actions   = ["sqs:SendMessage"]
    resources = ["arn:aws:sqs:ap-south-1:${local.account_id}:${local.name}-inbound-mail"]
    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = ["arn:aws:s3:::${local.inbound_bucket_name}"]
    }
  }
}

module "q_inbound" {
  count                      = var.ses_inbound_enabled ? 1 : 0
  source                     = "./modules/queue"
  name                       = "${local.name}-inbound-mail"
  kms_key_arn                = aws_kms_key.data.arn
  visibility_timeout_seconds = 300
  extra_policy_json          = data.aws_iam_policy_document.q_inbound_senders[0].json
}
