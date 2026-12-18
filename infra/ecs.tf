resource "aws_ecs_cluster" "main" {
  name = local.cluster_name

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_service_discovery_private_dns_namespace" "main" {
  name = "${local.name}.internal"
  vpc  = aws_vpc.main.id
}

resource "aws_service_discovery_service" "clamav" {
  name = "clamav"
  dns_config {
    namespace_id   = aws_service_discovery_private_dns_namespace.main.id
    routing_policy = "MULTIVALUE"
    dns_records {
      type = "A"
      ttl  = 10
    }
  }
  health_check_custom_config {
    failure_threshold = 1
  }
}

locals {
  # Uvicorn trusts X-Forwarded-* only from the ALB's subnets (threat model H-2), never from "*".
  trusted_proxies = join(",", aws_subnet.public[*].cidr_block)

  # Production settings require a TLS database URL for all three roles. A task that must not hold a credential
  # gets a URL with no password and a closed port, so it can parse the settings but connect to nothing.
  unusable_db_url = { for r in ["app_owner", "app_user", "app_worker"] : r => "postgresql+asyncpg://${r}@127.0.0.1:1/${local.db_name}?ssl=verify-full" }

  base_env = {
    INSUREIT_ENV        = "production"
    INSUREIT_APP_ORIGIN = "https://${local.app_fqdn}"
    INSUREIT_AWS_REGION = "ap-south-1"
    INSUREIT_KMS_KEY_ID = aws_kms_key.app.arn
  }

  service_env = merge(local.base_env, {
    INSUREIT_S3_BUCKET_FILES           = module.files_bucket.id
    INSUREIT_SQS_JOBS_QUEUE_URL        = module.q_jobs.url
    INSUREIT_SQS_MAIL_EVENTS_QUEUE_URL = module.q_mail_events.url
    INSUREIT_CLAMAV_HOST               = "clamav.${aws_service_discovery_private_dns_namespace.main.name}"
    INSUREIT_CLAMAV_PORT               = "3310"
    INSUREIT_MAIL_BACKEND              = "ses"
    INSUREIT_MAIL_DOMAIN               = var.mail_domain
    INSUREIT_SES_CONFIGURATION_SET     = aws_sesv2_configuration_set.main.configuration_set_name
    INSUREIT_SES_INBOUND_ENABLED       = tostring(var.ses_inbound_enabled)
    INSUREIT_INBOUND_MAIL_BUCKET       = var.ses_inbound_enabled ? module.inbound_bucket[0].id : ""
    INSUREIT_SQS_INBOUND_QUEUE_URL     = var.ses_inbound_enabled ? module.q_inbound[0].url : ""
    INSUREIT_MAILBOX_SECRET_PREFIX     = local.mailbox_secret_path
    INSUREIT_LOCAL_SCHEDULER_ENABLED   = "false"
    INSUREIT_GOOGLE_CLIENT_ID          = var.google_oauth_client_id
    INSUREIT_MICROSOFT_CLIENT_ID       = var.microsoft_oauth_client_id
    INSUREIT_API_ORIGIN                = "https://${local.api_fqdn}"
    FORWARDED_ALLOW_IPS                = local.trusted_proxies
  })

  signing_secrets = {
    INSUREIT_JWT_SECRET  = "${aws_secretsmanager_secret.signing.arn}:jwt_secret::"
    INSUREIT_HMAC_SECRET = "${aws_secretsmanager_secret.signing.arn}:hmac_secret::"
  }

  oauth_env_secrets = merge(
    local.google_enabled ? { INSUREIT_GOOGLE_CLIENT_SECRET = "${aws_secretsmanager_secret.google[0].arn}:client_secret::" } : {},
    local.microsoft_enabled ? { INSUREIT_MICROSOFT_CLIENT_SECRET = "${aws_secretsmanager_secret.microsoft[0].arn}:client_secret::" } : {},
  )

  common_container = {
    essential              = true
    user                   = "10001:10001"
    readonlyRootFilesystem = true
    stopTimeout            = 30
    mountPoints            = [{ sourceVolume = "tmp", containerPath = "/tmp", readOnly = false }]
    linuxParameters        = { initProcessEnabled = true, capabilities = { drop = ["ALL"] } }
  }

  api_secrets = merge(
    { INSUREIT_DATABASE_URL = "${aws_secretsmanager_secret.db["app_user"].arn}:url::" },
    local.signing_secrets, local.oauth_env_secrets,
  )
  worker_secrets = merge(
    { INSUREIT_WORKER_DATABASE_URL = "${aws_secretsmanager_secret.db["app_worker"].arn}:url::" },
    local.signing_secrets, local.oauth_env_secrets,
  )

  images = { for k, r in aws_ecr_repository.app : k => r.repository_url }
}

# ---- Task definitions ------------------------------------------------------------------------------------------------------

resource "aws_ecs_task_definition" "api" {
  family                   = "${local.name}-api"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.api_cpu
  memory                   = var.api_memory
  execution_role_arn       = aws_iam_role.exec["api"].arn
  task_role_arn            = aws_iam_role.task["api"].arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume {
    name = "tmp"
  }

  container_definitions = jsonencode([merge(local.common_container, {
    name         = "api"
    image        = "${local.images["api"]}:${var.image_tag}"
    portMappings = [{ containerPort = 8000, protocol = "tcp" }]
    environment = [for k, v in merge(local.service_env, {
      INSUREIT_WORKER_DATABASE_URL = local.unusable_db_url["app_worker"]
      INSUREIT_OWNER_DATABASE_URL  = local.unusable_db_url["app_owner"]
    }) : { name = k, value = v }]
    secrets = [for k, v in local.api_secrets : { name = k, valueFrom = v }]
    healthCheck = {
      command     = ["CMD", "python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"]
      interval    = 15
      timeout     = 5
      retries     = 3
      startPeriod = 30
    }
    logConfiguration = {
      logDriver = "awslogs"
      options   = { "awslogs-group" = aws_cloudwatch_log_group.app["api"].name, "awslogs-region" = "ap-south-1", "awslogs-stream-prefix" = "api" }
    }
  })])
}

resource "aws_ecs_task_definition" "worker" {
  family                   = "${local.name}-worker"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.worker_cpu
  memory                   = var.worker_memory
  execution_role_arn       = aws_iam_role.exec["worker"].arn
  task_role_arn            = aws_iam_role.task["worker"].arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume {
    name = "tmp"
  }

  container_definitions = jsonencode([merge(local.common_container, {
    name    = "worker"
    image   = "${local.images["worker"]}:${var.image_tag}"
    command = ["python", "-m", "app.jobs.worker"]
    environment = [for k, v in merge(local.service_env, {
      INSUREIT_DATABASE_URL       = local.unusable_db_url["app_user"]
      INSUREIT_OWNER_DATABASE_URL = local.unusable_db_url["app_owner"]
    }) : { name = k, value = v }]
    secrets = [for k, v in local.worker_secrets : { name = k, valueFrom = v }]
    logConfiguration = {
      logDriver = "awslogs"
      options   = { "awslogs-group" = aws_cloudwatch_log_group.app["worker"].name, "awslogs-region" = "ap-south-1", "awslogs-stream-prefix" = "worker" }
    }
  })])
}

resource "aws_ecs_task_definition" "clamav" {
  #checkov:skip=CKV_AWS_336:ClamAV writes its signature database, socket and config at start; a read-only root filesystem cannot be tested in the build workspace. Compensating controls: no task role, no secrets, inbound only from the worker, no data stored.
  #checkov:skip=CKV_AWS_97:The signature database is re-downloaded on start; no durable data, so EFS encryption in transit does not apply.
  family                   = "${local.name}-clamav"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.clamav_cpu
  memory                   = var.clamav_memory
  execution_role_arn       = aws_iam_role.exec["clamav"].arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([{
    name                   = "clamav"
    image                  = "${local.images["clamav"]}:${var.clamav_image}"
    essential              = true
    readonlyRootFilesystem = false
    stopTimeout            = 30
    portMappings           = [{ containerPort = 3310, protocol = "tcp" }]
    linuxParameters        = { initProcessEnabled = true, capabilities = { drop = ["ALL"] } }
    healthCheck = {
      command     = ["CMD-SHELL", "clamdcheck.sh || exit 1"]
      interval    = 30
      timeout     = 10
      retries     = 5
      startPeriod = 300
    }
    logConfiguration = {
      logDriver = "awslogs"
      options   = { "awslogs-group" = aws_cloudwatch_log_group.app["clamav"].name, "awslogs-region" = "ap-south-1", "awslogs-stream-prefix" = "clamav" }
    }
  }])
}

# One-off tasks. They are run by the deploy pipeline or the runbook, never as services.
resource "aws_ecs_task_definition" "bootstrap" {
  family                   = "${local.name}-bootstrap"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.exec["bootstrap"].arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume {
    name = "tmp"
  }

  container_definitions = jsonencode([merge(local.common_container, {
    name    = "bootstrap"
    image   = "${local.images["api"]}:${var.image_tag}"
    command = ["python", "/app/rds_bootstrap.py"]
    environment = [
      { name = "DB_HOST", value = aws_db_instance.main.address },
      { name = "DB_NAME", value = local.db_name },
    ]
    secrets = [
      { name = "MASTER_USERNAME", valueFrom = "${aws_db_instance.main.master_user_secret[0].secret_arn}:username::" },
      { name = "MASTER_PASSWORD", valueFrom = "${aws_db_instance.main.master_user_secret[0].secret_arn}:password::" },
      { name = "APP_OWNER_PASSWORD", valueFrom = "${aws_secretsmanager_secret.db["app_owner"].arn}:password::" },
      { name = "APP_USER_PASSWORD", valueFrom = "${aws_secretsmanager_secret.db["app_user"].arn}:password::" },
      { name = "APP_WORKER_PASSWORD", valueFrom = "${aws_secretsmanager_secret.db["app_worker"].arn}:password::" },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options   = { "awslogs-group" = aws_cloudwatch_log_group.app["ops"].name, "awslogs-region" = "ap-south-1", "awslogs-stream-prefix" = "bootstrap" }
    }
  })])
}

resource "aws_ecs_task_definition" "migrate" {
  family                   = "${local.name}-migrate"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.exec["migrate"].arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume {
    name = "tmp"
  }

  container_definitions = jsonencode([merge(local.common_container, {
    name    = "migrate"
    image   = "${local.images["api"]}:${var.image_tag}"
    command = ["alembic", "upgrade", "head"]
    environment = [for k, v in merge(local.base_env, {
      INSUREIT_DATABASE_URL        = local.unusable_db_url["app_user"]
      INSUREIT_WORKER_DATABASE_URL = local.unusable_db_url["app_worker"]
    }) : { name = k, value = v }]
    secrets = [for k, v in merge(
      { INSUREIT_OWNER_DATABASE_URL = "${aws_secretsmanager_secret.db["app_owner"].arn}:url::" },
      local.signing_secrets,
    ) : { name = k, valueFrom = v }]
    logConfiguration = {
      logDriver = "awslogs"
      options   = { "awslogs-group" = aws_cloudwatch_log_group.app["ops"].name, "awslogs-region" = "ap-south-1", "awslogs-stream-prefix" = "migrate" }
    }
  })])
}

# Seeds the first Platform Admin. The command is the backend's seed entry point (see runbook); it runs as app_user.
resource "aws_ecs_task_definition" "seed" {
  family                   = "${local.name}-seed"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.exec["seed"].arn
  task_role_arn            = aws_iam_role.task["seed"].arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume {
    name = "tmp"
  }

  container_definitions = jsonencode([merge(local.common_container, {
    name    = "seed"
    image   = "${local.images["api"]}:${var.image_tag}"
    command = ["python", "scripts/seed.py", "--name", var.platform_admin_name, "--email", var.platform_admin_email]
    environment = [for k, v in merge(local.base_env, {
      INSUREIT_WORKER_DATABASE_URL = local.unusable_db_url["app_worker"]
      INSUREIT_OWNER_DATABASE_URL  = local.unusable_db_url["app_owner"]
    }) : { name = k, value = v }]
    secrets = [for k, v in merge(
      { INSUREIT_DATABASE_URL = "${aws_secretsmanager_secret.db["app_user"].arn}:url::" },
      local.signing_secrets,
    ) : { name = k, valueFrom = v }]
    logConfiguration = {
      logDriver = "awslogs"
      options   = { "awslogs-group" = aws_cloudwatch_log_group.app["ops"].name, "awslogs-region" = "ap-south-1", "awslogs-stream-prefix" = "seed" }
    }
  })])
}

# ---- Services ------------------------------------------------------------------------------------------------------------------
# The deploy pipeline registers new task-definition revisions, so Terraform ignores task_definition drift.

resource "aws_ecs_service" "api" {
  name                              = "${local.name}-api"
  cluster                           = aws_ecs_cluster.main.id
  task_definition                   = aws_ecs_task_definition.api.arn
  desired_count                     = var.initial_deploy ? 0 : var.api_desired_count
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = 90
  propagate_tags                    = "SERVICE"
  enable_execute_command            = false

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.api.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = 8000
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  lifecycle {
    ignore_changes = [task_definition]
  }

  depends_on = [aws_lb_listener.https]
}

resource "aws_ecs_service" "worker" {
  name                   = "${local.name}-worker"
  cluster                = aws_ecs_cluster.main.id
  task_definition        = aws_ecs_task_definition.worker.arn
  desired_count          = var.initial_deploy ? 0 : var.worker_desired_count
  launch_type            = "FARGATE"
  propagate_tags         = "SERVICE"
  enable_execute_command = false

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.worker.id]
    assign_public_ip = false
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  lifecycle {
    ignore_changes = [task_definition]
  }
}

resource "aws_ecs_service" "clamav" {
  name                   = "${local.name}-clamav"
  cluster                = aws_ecs_cluster.main.id
  task_definition        = aws_ecs_task_definition.clamav.arn
  desired_count          = var.initial_deploy ? 0 : 1
  launch_type            = "FARGATE"
  propagate_tags         = "SERVICE"
  enable_execute_command = false

  # Replace the old task only after the new one has loaded its signatures.
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.clamav.id]
    assign_public_ip = false
  }

  service_registries {
    registry_arn = aws_service_discovery_service.clamav.arn
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  lifecycle {
    ignore_changes = [task_definition]
  }
}
