# One credential per database role. The API task can read only app_user, the worker only app_worker, and only the
# one-off migration task can read app_owner (threat model H-4). Passwords are alphanumeric so they are safe in a URL
# and in the bootstrap script. They are held in Terraform state, which is encrypted and access-controlled (bootstrap/).

resource "random_password" "db" {
  for_each = toset(["app_owner", "app_user", "app_worker"])
  length   = 40
  special  = false
}

resource "random_password" "jwt" {
  length  = 64
  special = false
}

resource "random_password" "hmac" {
  length  = 64
  special = false
}

resource "aws_secretsmanager_secret" "db" {
  #checkov:skip=CKV2_AWS_57:Rotation is a documented, reviewed procedure in docs/runbook.md (new password, bootstrap task, new secret version); an unreviewed rotation Lambda would need rights over database roles.
  for_each                = random_password.db
  name                    = "${local.name}/db/${each.key}"
  kms_key_id              = aws_kms_key.data.arn
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "db" {
  for_each  = aws_secretsmanager_secret.db
  secret_id = each.value.id
  secret_string = jsonencode({
    username = each.key
    password = random_password.db[each.key].result
    # ssl=verify-full is checked against the RDS CA bundle baked into the image (PGSSLROOTCERT).
    url = "postgresql+asyncpg://${each.key}:${random_password.db[each.key].result}@${aws_db_instance.main.address}:5432/${local.db_name}?ssl=verify-full"
  })
}

resource "aws_secretsmanager_secret" "signing" {
  #checkov:skip=CKV2_AWS_57:Rotated by the runbook procedure; rotating the JWT or HMAC key signs every user out or invalidates stored HMAC lookups, so it is a planned change.
  name                    = "${local.name}/app/signing"
  kms_key_id              = aws_kms_key.data.arn
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "signing" {
  secret_id = aws_secretsmanager_secret.signing.id
  secret_string = jsonencode({
    jwt_secret  = random_password.jwt.result
    hmac_secret = random_password.hmac.result
  })
}

resource "aws_secretsmanager_secret" "google" {
  #checkov:skip=CKV2_AWS_57:Third-party OAuth client secret; rotated at the provider and updated by the runbook.
  count                   = local.google_enabled ? 1 : 0
  name                    = "${local.name}/oauth/google"
  kms_key_id              = aws_kms_key.data.arn
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "google" {
  count         = local.google_enabled ? 1 : 0
  secret_id     = aws_secretsmanager_secret.google[0].id
  secret_string = jsonencode({ client_secret = var.google_oauth_client_secret })
}

resource "aws_secretsmanager_secret" "microsoft" {
  #checkov:skip=CKV2_AWS_57:Third-party OAuth client secret; rotated at the provider and updated by the runbook.
  count                   = local.microsoft_enabled ? 1 : 0
  name                    = "${local.name}/oauth/microsoft"
  kms_key_id              = aws_kms_key.data.arn
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "microsoft" {
  count         = local.microsoft_enabled ? 1 : 0
  secret_id     = aws_secretsmanager_secret.microsoft[0].id
  secret_string = jsonencode({ client_secret = var.microsoft_oauth_client_secret })
}
