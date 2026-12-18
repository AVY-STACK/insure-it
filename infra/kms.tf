# Two keys: "data" protects storage and queues, "app" is used only by the application for per-company data keys.

data "aws_iam_policy_document" "kms_data" {
  #checkov:skip=CKV_AWS_109:A KMS key policy must let the account root administer the key; all other access is by IAM and is least-privilege.
  #checkov:skip=CKV_AWS_111:Same as above; "*" in a key policy means "this key".
  #checkov:skip=CKV_AWS_356:Same as above; resource "*" in a key policy refers to the key itself.
  statement {
    sid       = "AccountAdministration"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.account_id}:root"]
    }
  }

  statement {
    sid       = "CloudWatchLogs"
    actions   = ["kms:Encrypt*", "kms:Decrypt*", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:Describe*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["logs.ap-south-1.amazonaws.com"]
    }
    condition {
      test     = "ArnLike"
      variable = "kms:EncryptionContext:aws:logs:arn"
      values   = ["arn:aws:logs:ap-south-1:${local.account_id}:log-group:*"]
    }
  }

  statement {
    sid       = "ServicesPublishingToEncryptedQueuesAndTopics"
    actions   = ["kms:GenerateDataKey*", "kms:Decrypt"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com", "s3.amazonaws.com", "sns.amazonaws.com", "ses.amazonaws.com", "events.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_kms_key" "data" {
  description             = "${local.name} data: S3, RDS, SQS, SNS, Secrets Manager, logs, ECR"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.kms_data.json
}

resource "aws_kms_alias" "data" {
  name          = "alias/${local.name}-data"
  target_key_id = aws_kms_key.data.key_id
}

data "aws_iam_policy_document" "kms_app" {
  #checkov:skip=CKV_AWS_109:A KMS key policy must let the account root administer the key; the api and worker task roles get only GenerateDataKey and Decrypt through IAM.
  #checkov:skip=CKV_AWS_111:Same as above.
  #checkov:skip=CKV_AWS_356:Resource "*" in a key policy refers to the key itself.
  statement {
    sid       = "AccountAdministration"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.account_id}:root"]
    }
  }
}

resource "aws_kms_key" "app" {
  description             = "${local.name} application envelope keys (per-company data keys)"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.kms_app.json
}

resource "aws_kms_alias" "app" {
  name          = "alias/${local.name}-app"
  target_key_id = aws_kms_key.app.key_id
}
