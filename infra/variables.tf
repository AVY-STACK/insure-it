# ---- Required inputs (spec section 1) -------------------------------------------------------------------------

variable "root_domain" {
  description = "Root domain for the app, for example insure-it.example.com. App is app.<root_domain>, API is api.<root_domain>."
  type        = string
  validation {
    condition     = can(regex("^([a-z0-9]([a-z0-9-]*[a-z0-9])?\\.)+[a-z]{2,}$", var.root_domain))
    error_message = "root_domain must be a lower-case DNS name."
  }
}

variable "hosted_zone_id" {
  description = "Route 53 hosted zone ID that serves root_domain"
  type        = string
  validation {
    condition     = can(regex("^Z[A-Z0-9]{8,32}$", var.hosted_zone_id))
    error_message = "hosted_zone_id must look like Z0123456789ABCDEFGHIJ."
  }
}

variable "mail_domain" {
  description = "Domain for per-claim addresses, for example claims.insure-it.example.com. Must be root_domain or a sub-domain of it."
  type        = string
}

variable "alert_email" {
  description = "Address that receives CloudWatch alarms. AWS sends a confirmation mail that must be accepted."
  type        = string
  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}

variable "platform_admin_email" {
  description = "Email of the first Platform Admin, passed to the one-off seed task (not stored in a secret)."
  type        = string
  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.platform_admin_email))
    error_message = "platform_admin_email must be an email address."
  }
}

variable "platform_admin_name" {
  description = "Display name of the first Platform Admin (the seed script needs one)"
  type        = string
  default     = "Platform Admin"
}

# ---- Optional inputs: empty switches the feature off ---------------------------------------------------------

variable "google_oauth_client_id" {
  description = "Google Workspace mail connection. Empty disables it (shown as Not configured)."
  type        = string
  default     = ""
}

variable "google_oauth_client_secret" {
  description = "Prefer TF_VAR_google_oauth_client_secret in the shell over a tfvars file."
  type        = string
  default     = ""
  sensitive   = true
}

variable "microsoft_oauth_client_id" {
  description = "Microsoft 365 mail connection. Empty disables it."
  type        = string
  default     = ""
}

variable "microsoft_oauth_client_secret" {
  description = "Prefer TF_VAR_microsoft_oauth_client_secret in the shell over a tfvars file."
  type        = string
  default     = ""
  sensitive   = true
}

variable "ses_inbound_enabled" {
  description = "Create the SES receipt rule, inbound-mail bucket and queue. Default off: SES receiving in ap-south-1 is not confirmed. Another region is never used."
  type        = bool
  default     = false
}

variable "github_repository" {
  description = "owner/repo allowed to assume the deploy role through GitHub OIDC. Empty creates no deploy role."
  type        = string
  default     = ""
  validation {
    condition     = var.github_repository == "" || can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "github_repository must be owner/repo or empty."
  }
}

variable "github_environment" {
  description = "GitHub environment whose jobs may assume the deploy role. It must require reviewers."
  type        = string
  default     = "production"
}

variable "create_github_oidc_provider" {
  description = "Create the account-wide GitHub OIDC provider. Set false if the account already has one."
  type        = bool
  default     = true
}

# ---- Sizing and behaviour ---------------------------------------------------------------------------------------

variable "project" {
  type    = string
  default = "insureit"
}

variable "environment" {
  type    = string
  default = "production"
  validation {
    condition     = contains(["dev", "staging", "production"], var.environment)
    error_message = "environment must be dev, staging or production."
  }
}

variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "single_nat_gateway" {
  description = "One NAT gateway instead of one per AZ. Cheaper, but an AZ outage then cuts outbound access."
  type        = bool
  default     = false
}

variable "initial_deploy" {
  description = "Set true for the first apply: services are created with zero tasks until images are pushed."
  type        = bool
  default     = false
}

variable "image_tag" {
  description = "Tag used in the initial task definitions. The deploy pipeline registers newer revisions."
  type        = string
  default     = "initial"
}

variable "clamav_image" {
  description = "ClamAV image mirrored into ECR (Docker Hub is not pulled at run time). Tag in the clamav repository."
  type        = string
  default     = "1.4"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.medium"
}

variable "db_allocated_storage" {
  type    = number
  default = 50
}

variable "db_max_allocated_storage" {
  type    = number
  default = 500
}

variable "db_multi_az" {
  type    = bool
  default = true
}

variable "api_desired_count" {
  type    = number
  default = 2
}

variable "worker_desired_count" {
  type    = number
  default = 1
}

variable "api_cpu" {
  type    = number
  default = 512
}

variable "api_memory" {
  type    = number
  default = 1024
}

variable "worker_cpu" {
  type    = number
  default = 1024
}

variable "worker_memory" {
  type    = number
  default = 2048
}

variable "clamav_cpu" {
  type    = number
  default = 2048
}

variable "clamav_memory" {
  description = "ClamAV loads its signatures twice while reloading; below 4 GiB it is killed."
  type        = number
  default     = 6144
}

variable "log_retention_days" {
  description = "Spec section 16 says 30. Threat model U-9 asks the adviser to confirm before go-live."
  type        = number
  default     = 30
}

variable "access_log_retention_days" {
  type    = number
  default = 90
}

variable "file_noncurrent_retention_days" {
  description = "Days that replaced or deleted file versions stay recoverable"
  type        = number
  default     = 90
}

variable "waf_rate_limit_general" {
  description = "Requests per 5 minutes per IP on the whole API"
  type        = number
  default     = 2000
}

variable "waf_rate_limit_sensitive" {
  description = "Requests per 5 minutes per IP on sign-in and public link paths"
  type        = number
  default     = 100
}

variable "waf_sensitive_path_prefixes" {
  description = "Path prefixes that get the stricter rate limit (contract with the backend router)"
  type        = list(string)
  default     = ["/api/v1/auth/", "/api/v1/public/"]
  validation {
    condition     = length(var.waf_sensitive_path_prefixes) >= 2
    error_message = "Give at least two prefixes (the WAF or-statement needs two or more)."
  }
}

variable "alarm_failed_signins_per_5m" {
  type    = number
  default = 50
}

variable "alarm_app_errors_per_5m" {
  type    = number
  default = 25
}

variable "alarm_5xx_percent" {
  type    = number
  default = 5
}

variable "alarm_rds_cpu_percent" {
  type    = number
  default = 80
}

variable "alarm_rds_free_storage_bytes" {
  type    = number
  default = 10737418240
}
