resource "aws_cloudwatch_log_group" "dashboard" {
  name              = "/ecs/${local.name}"
  retention_in_days = 7
  tags              = local.tags
}

resource "aws_ecs_cluster" "main" {
  name = "${local.name}-cluster"

  setting {
    name  = "containerInsights"
    value = "disabled" # Insights bills per metric; not worth it for a demo
  }

  tags = local.tags
}

resource "aws_ecs_task_definition" "dashboard" {
  family                   = local.name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc" # mandatory for Fargate
  cpu                      = 512      # 0.5 vCPU
  memory                   = 1024     # 1 GB

  # Both roles are the pre-existing LabRole. execution_role pulls the image
  # and writes logs; task_role is what the app itself would use for AWS calls.
  execution_role_arn = data.aws_iam_role.lab_role.arn
  task_role_arn      = data.aws_iam_role.lab_role.arn

  container_definitions = jsonencode([{
    name      = local.name
    image     = "${aws_ecr_repository.dashboard.repository_url}:${var.image_tag}"
    essential = true

    portMappings = [{
      containerPort = local.container_port
      protocol      = "tcp"
    }]

    environment = [
      { name = "API_BASE_URL", value = var.api_base_url },
    ]

    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.dashboard.name
        "awslogs-region"        = "us-east-1"
        "awslogs-stream-prefix" = "ecs"
      }
    }

    healthCheck = {
      command     = ["CMD-SHELL", "curl -f http://localhost:${local.container_port}/_stcore/health || exit 1"]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 30
    }
  }])

  tags = local.tags
}

resource "aws_ecs_service" "dashboard" {
  name            = local.name
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.dashboard.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets         = data.aws_subnets.default.ids
    security_groups = [aws_security_group.task.id]
    # Required: default-VPC subnets have an internet gateway but no NAT, so
    # without a public IP the task cannot reach ECR to pull its own image.
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.dashboard.arn
    container_name   = local.name
    container_port   = local.container_port
  }

  # Give the container time to boot before health checks start counting.
  health_check_grace_period_seconds = 60

  # The listener must exist before the service registers targets.
  depends_on = [aws_lb_listener.http]

  tags = local.tags
}
