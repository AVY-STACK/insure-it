data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
data "aws_availability_zones" "available" {
  state = "available"
  # Pin two zones by identity so the set cannot change when AWS adds a zone.
  filter {
    name   = "zone-id"
    values = ["aps1-az1", "aps1-az2"]
  }
}
data "aws_elb_service_account" "main" {}

locals {
  region     = "ap-south-1"
  account_id = data.aws_caller_identity.current.account_id
  name       = "${var.project}-${var.environment}"
  azs        = slice(data.aws_availability_zones.available.names, 0, 2)

  app_fqdn = "app.${var.root_domain}"
  api_fqdn = "api.${var.root_domain}"

  tags = {
    Project     = var.project
    Environment = var.environment
    ManagedBy   = "terraform"
    DataRegion  = "ap-south-1"
  }

  google_enabled    = var.google_oauth_client_id != "" && nonsensitive(var.google_oauth_client_secret != "")
  microsoft_enabled = var.microsoft_oauth_client_id != "" && nonsensitive(var.microsoft_oauth_client_secret != "")

  db_name        = "insureit"
  db_master_user = "insureit_admin"

  # Names are static so policies can reference ARNs without creating dependency cycles.
  files_bucket_name   = "${local.name}-files-${local.account_id}"
  web_bucket_name     = "${local.name}-web-${local.account_id}"
  inbound_bucket_name = "${local.name}-inbound-mail-${local.account_id}"
  logs_bucket_name    = "${local.name}-logs-${local.account_id}"
  cf_logs_bucket_name = "${local.name}-cf-logs-${local.account_id}"
  mailbox_secret_path = "${local.name}/mailbox"
}

check "region_is_mumbai" {
  assert {
    condition     = data.aws_region.current.name == "ap-south-1"
    error_message = "All customer data stays in ap-south-1."
  }
}

check "mail_domain_inside_root_domain" {
  assert {
    condition     = var.mail_domain == var.root_domain || endswith(var.mail_domain, ".${var.root_domain}")
    error_message = "mail_domain must be root_domain or a sub-domain of it, so the hosted zone can serve it."
  }
}
