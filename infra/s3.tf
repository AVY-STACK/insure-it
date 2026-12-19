# ---- Log buckets (written by AWS log delivery, which supports SSE-S3 only) --------------------------------------------

data "aws_iam_policy_document" "logs_bucket" {
  statement {
    sid       = "AlbAccessLogs"
    actions   = ["s3:PutObject"]
    resources = ["arn:aws:s3:::${local.logs_bucket_name}/alb/AWSLogs/${local.account_id}/*"]
    principals {
      type        = "AWS"
      identifiers = [data.aws_elb_service_account.main.arn]
    }
  }

  statement {
    sid       = "S3ServerAccessLogs"
    actions   = ["s3:PutObject"]
    resources = ["arn:aws:s3:::${local.logs_bucket_name}/s3/*"]
    principals {
      type        = "Service"
      identifiers = ["logging.s3.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

module "logs_bucket" {
  source                     = "./modules/private_bucket"
  name                       = local.logs_bucket_name
  kms_key_arn                = null
  extra_policy_json          = data.aws_iam_policy_document.logs_bucket.json
  expire_all_days            = var.access_log_retention_days
  noncurrent_expiration_days = 7
}

module "cf_logs_bucket" {
  source                     = "./modules/private_bucket"
  name                       = local.cf_logs_bucket_name
  kms_key_arn                = null
  object_ownership           = "BucketOwnerPreferred" # CloudFront standard logging still uses ACL delivery
  expire_all_days            = var.access_log_retention_days
  noncurrent_expiration_days = 7
}

# ---- Customer files ------------------------------------------------------------------------------------------------------
# Prefixes: quarantine/ (pre-signed PUT only, expires after 1 day), g/<group>/c/<company>/... (clean files),
# shared/templates/ (approved templates, no tenant IDs in the key).

module "files_bucket" {
  source                     = "./modules/private_bucket"
  name                       = local.files_bucket_name
  kms_key_arn                = aws_kms_key.data.arn
  access_logging             = true
  access_log_bucket          = module.logs_bucket.log_target_id
  access_log_prefix          = "s3/files/"
  noncurrent_expiration_days = var.file_noncurrent_retention_days
  expire_prefix_rules        = [{ id = "quarantine-1-day", prefix = "quarantine/", days = 1 }]
  cors_rules = [{
    allowed_origins = ["https://${local.app_fqdn}"]
    allowed_methods = ["PUT", "GET"]
    allowed_headers = ["*"]
    expose_headers  = ["ETag", "x-amz-version-id"]
    max_age_seconds = 300
  }]
}

# ---- SPA (static files only; read through CloudFront origin access control) ----------------------------------------------

data "aws_iam_policy_document" "web_bucket" {
  statement {
    sid       = "CloudFrontRead"
    actions   = ["s3:GetObject"]
    resources = ["arn:aws:s3:::${local.web_bucket_name}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.spa.arn]
    }
  }
}

module "web_bucket" {
  source                     = "./modules/private_bucket"
  name                       = local.web_bucket_name
  kms_key_arn                = null # public static files served by CloudFront OAC; SSE-S3
  access_logging             = true
  access_log_bucket          = module.logs_bucket.log_target_id
  access_log_prefix          = "s3/web/"
  extra_policy_json          = data.aws_iam_policy_document.web_bucket.json
  noncurrent_expiration_days = 30
}

# ---- Inbound mail (only when SES receiving is confirmed in ap-south-1) ---------------------------------------------------

data "aws_iam_policy_document" "inbound_bucket" {
  count = var.ses_inbound_enabled ? 1 : 0
  statement {
    sid       = "SesWrite"
    actions   = ["s3:PutObject"]
    resources = ["arn:aws:s3:::${local.inbound_bucket_name}/inbound/*"]
    principals {
      type        = "Service"
      identifiers = ["ses.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

module "inbound_bucket" {
  count                      = var.ses_inbound_enabled ? 1 : 0
  source                     = "./modules/private_bucket"
  name                       = local.inbound_bucket_name
  kms_key_arn                = aws_kms_key.data.arn
  access_logging             = true
  access_log_bucket          = module.logs_bucket.log_target_id
  access_log_prefix          = "s3/inbound/"
  extra_policy_json          = data.aws_iam_policy_document.inbound_bucket[0].json
  noncurrent_expiration_days = 30
}

resource "aws_s3_bucket_notification" "inbound" {
  count  = var.ses_inbound_enabled ? 1 : 0
  bucket = module.inbound_bucket[0].id
  queue {
    queue_arn     = module.q_inbound[0].arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "inbound/"
  }
}
