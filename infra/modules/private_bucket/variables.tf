variable "name" {
  description = "Bucket name"
  type        = string
}

variable "kms_key_arn" {
  description = "SSE-KMS key. Null means SSE-S3 (only for buckets written by AWS log delivery or served by CloudFront OAC)."
  type        = string
  default     = null
}

variable "versioning" {
  type    = bool
  default = true
}

variable "access_logging" {
  description = "Send S3 server access logs to access_log_bucket"
  type        = bool
  default     = false
}

variable "access_log_bucket" {
  description = "Bucket that receives S3 server access logs (used when access_logging is true)"
  type        = string
  default     = null
}

variable "access_log_prefix" {
  type    = string
  default = null
}

variable "extra_policy_json" {
  description = "Additional bucket policy statements as a policy document JSON"
  type        = string
  default     = null
}

variable "object_ownership" {
  type    = string
  default = "BucketOwnerEnforced"
}

variable "noncurrent_expiration_days" {
  description = "Days after which non-current versions are removed (older versions of files are deleted by version too)"
  type        = number
  default     = 90
}

variable "expire_prefix_rules" {
  description = "Expire current objects under a prefix after N days"
  type = list(object({
    id     = string
    prefix = string
    days   = number
  }))
  default = []
}

variable "expire_all_days" {
  description = "Expire every object after N days (log buckets). Null keeps objects."
  type        = number
  default     = null
}

variable "cors_rules" {
  type = list(object({
    allowed_origins = list(string)
    allowed_methods = list(string)
    allowed_headers = list(string)
    expose_headers  = list(string)
    max_age_seconds = number
  }))
  default = []
}
