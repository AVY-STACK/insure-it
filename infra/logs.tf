resource "aws_cloudwatch_log_group" "app" {
  #checkov:skip=CKV_AWS_338:Spec section 16 sets 30-day retention; threat model U-9 asks the adviser to confirm before go-live. Value is var.log_retention_days.
  for_each          = toset(["api", "worker", "clamav", "ops", "vpc-flow"])
  name              = "/${local.name}/${each.key}"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.data.arn
}

# RDS creates these groups on first export; creating them first keeps retention and encryption under control.
resource "aws_cloudwatch_log_group" "rds" {
  #checkov:skip=CKV_AWS_338:Same retention decision as the application log groups.
  for_each          = toset(["postgresql", "upgrade"])
  name              = "/aws/rds/instance/${local.name}-db/${each.key}"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.data.arn
}

# WAF log group names must start with aws-waf-logs-. Headers that carry credentials are redacted in waf.tf.
resource "aws_cloudwatch_log_group" "waf" {
  #checkov:skip=CKV_AWS_338:Same retention decision as the application log groups.
  name              = "aws-waf-logs-${local.name}"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.data.arn
}

data "aws_iam_policy_document" "waf_log_delivery" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.waf.arn}:*"]
    principals {
      type        = "Service"
      identifiers = ["delivery.logs.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_cloudwatch_log_resource_policy" "waf" {
  policy_name     = "${local.name}-waf-log-delivery"
  policy_document = data.aws_iam_policy_document.waf_log_delivery.json
}
