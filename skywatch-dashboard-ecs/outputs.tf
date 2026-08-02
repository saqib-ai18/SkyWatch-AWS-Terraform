output "dashboard_url" {
  description = "Open this once the target is healthy (~2 minutes after apply)"
  value       = "http://${aws_lb.dashboard.dns_name}"
}

output "ecr_repository_url" {
  description = "Push the image here before creating the service"
  value       = aws_ecr_repository.dashboard.repository_url
}

output "account_id" {
  value = data.aws_caller_identity.current.account_id
}

output "cluster_name" { value = aws_ecs_cluster.main.name }
output "service_name" { value = aws_ecs_service.dashboard.name }
output "log_group" { value = aws_cloudwatch_log_group.dashboard.name }

output "task_role_arn" {
  description = "Should end in /LabRole"
  value       = data.aws_iam_role.lab_role.arn
}
