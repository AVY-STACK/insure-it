# SES sending in ap-south-1 for mail_domain. Inbound receiving is a variable, default off (spec section 8.4):
# availability in ap-south-1 is not confirmed, and no other region is ever used.

resource "aws_sesv2_email_identity" "mail" {
  email_identity         = var.mail_domain
  configuration_set_name = aws_sesv2_configuration_set.main.configuration_set_name

  dkim_signing_attributes {
    next_signing_key_length = "RSA_2048_BIT"
  }
}

resource "aws_sesv2_email_identity_mail_from_attributes" "mail" {
  email_identity         = aws_sesv2_email_identity.mail.email_identity
  mail_from_domain       = "bounce.${var.mail_domain}"
  behavior_on_mx_failure = "REJECT_MESSAGE"
}

resource "aws_sesv2_configuration_set" "main" {
  configuration_set_name = local.name

  delivery_options {
    tls_policy = "REQUIRE"
  }
  reputation_options {
    reputation_metrics_enabled = true
  }
  sending_options {
    sending_enabled = true
  }
  suppression_options {
    suppressed_reasons = ["BOUNCE", "COMPLAINT"]
  }
}

# Bounces and complaints -> SNS -> queue -> worker (suppress the address, notify the coordinator).
resource "aws_sns_topic" "ses_events" {
  name              = "${local.name}-ses-events"
  kms_master_key_id = aws_kms_key.data.id
}

data "aws_iam_policy_document" "ses_events_topic" {
  statement {
    sid       = "SesPublish"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.ses_events.arn]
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

resource "aws_sns_topic_policy" "ses_events" {
  arn    = aws_sns_topic.ses_events.arn
  policy = data.aws_iam_policy_document.ses_events_topic.json
}

resource "aws_sns_topic_subscription" "ses_events_to_queue" {
  topic_arn            = aws_sns_topic.ses_events.arn
  protocol             = "sqs"
  endpoint             = module.q_mail_events.arn
  raw_message_delivery = true
}

resource "aws_sesv2_configuration_set_event_destination" "bounces" {
  configuration_set_name = aws_sesv2_configuration_set.main.configuration_set_name
  event_destination_name = "bounces-and-complaints"

  event_destination {
    enabled              = true
    matching_event_types = ["BOUNCE", "COMPLAINT", "REJECT"]
    sns_destination {
      topic_arn = aws_sns_topic.ses_events.arn
    }
  }
}

# ---- DNS: DKIM, SPF, MAIL FROM, DMARC ------------------------------------------------------------------------------

resource "aws_route53_record" "dkim" {
  count   = 3
  zone_id = var.hosted_zone_id
  name    = "${aws_sesv2_email_identity.mail.dkim_signing_attributes[0].tokens[count.index]}._domainkey.${var.mail_domain}"
  type    = "CNAME"
  ttl     = 300
  records = ["${aws_sesv2_email_identity.mail.dkim_signing_attributes[0].tokens[count.index]}.dkim.amazonses.com"]
}

resource "aws_route53_record" "mail_from_mx" {
  zone_id = var.hosted_zone_id
  name    = "bounce.${var.mail_domain}"
  type    = "MX"
  ttl     = 300
  records = ["10 feedback-smtp.ap-south-1.amazonses.com"]
}

resource "aws_route53_record" "mail_from_spf" {
  zone_id = var.hosted_zone_id
  name    = "bounce.${var.mail_domain}"
  type    = "TXT"
  ttl     = 300
  records = ["v=spf1 include:amazonses.com -all"]
}

resource "aws_route53_record" "domain_spf" {
  zone_id = var.hosted_zone_id
  name    = var.mail_domain
  type    = "TXT"
  ttl     = 300
  records = ["v=spf1 include:amazonses.com -all"]
}

resource "aws_route53_record" "dmarc" {
  zone_id = var.hosted_zone_id
  name    = "_dmarc.${var.mail_domain}"
  type    = "TXT"
  ttl     = 300
  records = ["v=DMARC1; p=quarantine; pct=100; adkim=s; aspf=s"]
}

# ---- Inbound (off by default) -----------------------------------------------------------------------------------------------

resource "aws_route53_record" "inbound_mx" {
  count   = var.ses_inbound_enabled ? 1 : 0
  zone_id = var.hosted_zone_id
  name    = var.mail_domain
  type    = "MX"
  ttl     = 300
  records = ["10 inbound-smtp.ap-south-1.amazonaws.com"]
}

resource "aws_ses_receipt_rule_set" "main" {
  count         = var.ses_inbound_enabled ? 1 : 0
  rule_set_name = local.name
}

resource "aws_ses_receipt_rule" "claims" {
  count         = var.ses_inbound_enabled ? 1 : 0
  name          = "claim-replies"
  rule_set_name = aws_ses_receipt_rule_set.main[0].rule_set_name
  recipients    = [var.mail_domain]
  enabled       = true
  scan_enabled  = true
  tls_policy    = "Require"

  s3_action {
    position          = 1
    bucket_name       = module.inbound_bucket[0].id
    object_key_prefix = "inbound/"
    kms_key_arn       = aws_kms_key.data.arn
  }
}

# The active rule set is account-wide; enabling it replaces any other rule set in this account and region.
resource "aws_ses_active_receipt_rule_set" "main" {
  count         = var.ses_inbound_enabled ? 1 : 0
  rule_set_name = aws_ses_receipt_rule_set.main[0].rule_set_name
}
