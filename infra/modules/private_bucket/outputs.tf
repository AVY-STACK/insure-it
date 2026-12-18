output "id" {
  value = aws_s3_bucket.this.id
}

output "arn" {
  value = aws_s3_bucket.this.arn
}

output "bucket_regional_domain_name" {
  value = aws_s3_bucket.this.bucket_regional_domain_name
}

# Same value as id, but only known once the bucket policy exists. Use it as the target of access logging so the
# log-delivery statements are in place before logging is switched on.
output "log_target_id" {
  value = aws_s3_bucket_policy.this.bucket
}
