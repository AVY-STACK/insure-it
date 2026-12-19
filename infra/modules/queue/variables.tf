variable "name" {
  type = string
}

variable "kms_key_arn" {
  type = string
}

variable "visibility_timeout_seconds" {
  type    = number
  default = 120
}

variable "max_receive_count" {
  type    = number
  default = 5
}

variable "extra_policy_json" {
  description = "Policy document JSON allowing AWS services to send to the queue"
  type        = string
  default     = null
}
