output "app_url" {
  value = "https://${local.app_fqdn}"
}

output "api_url" {
  value = "https://${local.api_fqdn}"
}

output "ecs_cluster" {
  value = aws_ecs_cluster.main.name
}

output "name_prefix" {
  value = local.name
}

output "private_subnet_ids" {
  description = "Comma-separated, for the deploy workflow variable PRIVATE_SUBNETS"
  value       = join(",", aws_subnet.private[*].id)
}

output "ops_security_group_id" {
  value = aws_security_group.ops.id
}

output "ecr_registry" {
  value = "${local.account_id}.dkr.ecr.ap-south-1.amazonaws.com"
}

output "ecr_repositories" {
  value = { for k, r in aws_ecr_repository.app : k => r.repository_url }
}

output "web_bucket" {
  value = module.web_bucket.id
}

output "cloudfront_distribution_id" {
  value = aws_cloudfront_distribution.spa.id
}

output "deploy_role_arn" {
  value = var.github_repository == "" ? "" : aws_iam_role.deploy[0].arn
}

output "kms_app_key_arn" {
  value = aws_kms_key.app.arn
}

output "rds_endpoint" {
  value = aws_db_instance.main.address
}

output "ses_dkim_note" {
  value = "DKIM, SPF, MAIL FROM and DMARC records are created in the hosted zone. SES starts in sandbox: request production access in the console."
}

output "ses_inbound" {
  value = var.ses_inbound_enabled ? "enabled in ap-south-1" : "off: replies go to the connected mailbox or the coordinator"
}
