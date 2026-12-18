resource "aws_sns_topic" "alerts" {
  name              = "${local.name}-alerts"
  kms_master_key_id = aws_kms_key.data.id
}

data "aws_iam_policy_document" "alerts_topic" {
  statement {
    sid       = "CloudWatchPublish"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = data.aws_iam_policy_document.alerts_topic.json
}

resource "aws_sns_topic_subscription" "alert_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# ---- Log metrics. The API logs only allow-listed fields (api/app/core/logs.py), so these filters see no personal data.

resource "aws_cloudwatch_log_metric_filter" "failed_signins" {
  name           = "${local.name}-failed-signins"
  log_group_name = aws_cloudwatch_log_group.app["api"].name
  pattern        = "{ $.event = \"auth.signin_failed\" }"
  metric_transformation {
    name      = "FailedSignins"
    namespace = "InsureIT/${var.environment}"
    value     = "1"
  }
}

resource "aws_cloudwatch_log_metric_filter" "app_errors" {
  for_each       = toset(["api", "worker"])
  name           = "${local.name}-${each.key}-errors"
  log_group_name = aws_cloudwatch_log_group.app[each.key].name
  pattern        = "{ $.status >= 500 || $.error_type = * }"
  metric_transformation {
    name      = "AppErrors-${each.key}"
    namespace = "InsureIT/${var.environment}"
    value     = "1"
  }
}

# ---- Alarms ---------------------------------------------------------------------------------------------------------------------

resource "aws_cloudwatch_metric_alarm" "alb_5xx_rate" {
  alarm_name          = "${local.name}-alb-5xx-rate"
  alarm_description   = "More than ${var.alarm_5xx_percent} percent of requests ended in a 5xx"
  comparison_operator = "GreaterThanThreshold"
  threshold           = var.alarm_5xx_percent
  evaluation_periods  = 2
  datapoints_to_alarm = 2
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  metric_query {
    id          = "rate"
    expression  = "IF(requests > 20, 100 * errors / requests, 0)"
    label       = "5xx percent"
    return_data = true
  }
  metric_query {
    id = "errors"
    metric {
      metric_name = "HTTPCode_Target_5XX_Count"
      namespace   = "AWS/ApplicationELB"
      period      = 300
      stat        = "Sum"
      dimensions  = { LoadBalancer = aws_lb.main.arn_suffix }
    }
  }
  metric_query {
    id = "requests"
    metric {
      metric_name = "RequestCount"
      namespace   = "AWS/ApplicationELB"
      period      = 300
      stat        = "Sum"
      dimensions  = { LoadBalancer = aws_lb.main.arn_suffix }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "api_unhealthy" {
  alarm_name          = "${local.name}-api-unhealthy-targets"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  evaluation_periods  = 3
  metric_name         = "UnHealthyHostCount"
  namespace           = "AWS/ApplicationELB"
  period              = 60
  statistic           = "Maximum"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  dimensions = {
    LoadBalancer = aws_lb.main.arn_suffix
    TargetGroup  = aws_lb_target_group.api.arn_suffix
  }
}

resource "aws_cloudwatch_metric_alarm" "dlq_depth" {
  for_each = merge(
    {
      jobs        = module.q_jobs.dlq_name
      mail_events = module.q_mail_events.dlq_name
    },
    var.ses_inbound_enabled ? { inbound = module.q_inbound[0].dlq_name } : {},
  )
  alarm_name          = "${local.name}-dlq-${each.key}"
  alarm_description   = "A message failed five times and is in the dead-letter queue"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 300
  statistic           = "Maximum"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  dimensions          = { QueueName = each.value }
}

resource "aws_cloudwatch_metric_alarm" "rds_cpu" {
  alarm_name          = "${local.name}-rds-cpu"
  comparison_operator = "GreaterThanThreshold"
  threshold           = var.alarm_rds_cpu_percent
  evaluation_periods  = 3
  metric_name         = "CPUUtilization"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Average"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  dimensions          = { DBInstanceIdentifier = aws_db_instance.main.identifier }
}

resource "aws_cloudwatch_metric_alarm" "rds_storage" {
  alarm_name          = "${local.name}-rds-free-storage"
  comparison_operator = "LessThanThreshold"
  threshold           = var.alarm_rds_free_storage_bytes
  evaluation_periods  = 1
  metric_name         = "FreeStorageSpace"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Minimum"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  dimensions          = { DBInstanceIdentifier = aws_db_instance.main.identifier }
}

resource "aws_cloudwatch_metric_alarm" "failed_signins" {
  alarm_name          = "${local.name}-failed-signin-spike"
  alarm_description   = "Failed sign-ins above ${var.alarm_failed_signins_per_5m} in 5 minutes"
  comparison_operator = "GreaterThanThreshold"
  threshold           = var.alarm_failed_signins_per_5m
  evaluation_periods  = 1
  metric_name         = "FailedSignins"
  namespace           = "InsureIT/${var.environment}"
  period              = 300
  statistic           = "Sum"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  depends_on          = [aws_cloudwatch_log_metric_filter.failed_signins]
}

resource "aws_cloudwatch_metric_alarm" "app_errors" {
  for_each            = toset(["api", "worker"])
  alarm_name          = "${local.name}-${each.key}-error-spike"
  comparison_operator = "GreaterThanThreshold"
  threshold           = var.alarm_app_errors_per_5m
  evaluation_periods  = 1
  metric_name         = "AppErrors-${each.key}"
  namespace           = "InsureIT/${var.environment}"
  period              = 300
  statistic           = "Sum"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  depends_on          = [aws_cloudwatch_log_metric_filter.app_errors]
}

resource "aws_cloudwatch_metric_alarm" "service_tasks" {
  for_each            = { api = 1, worker = 1, clamav = 1 }
  alarm_name          = "${local.name}-${each.key}-tasks-down"
  alarm_description   = "Fewer running tasks than the minimum"
  comparison_operator = "LessThanThreshold"
  threshold           = each.value
  evaluation_periods  = 3
  metric_name         = "RunningTaskCount"
  namespace           = "ECS/ContainerInsights"
  period              = 60
  statistic           = "Minimum"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  dimensions = {
    ClusterName = aws_ecs_cluster.main.name
    ServiceName = "${local.name}-${each.key}"
  }
}
