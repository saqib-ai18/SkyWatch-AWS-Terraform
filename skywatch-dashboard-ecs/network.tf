# Public HTTP in to the load balancer.
resource "aws_security_group" "alb" {
  name        = "${local.name}-alb"
  description = "Public HTTP to the dashboard load balancer"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "HTTP from anywhere"
    protocol    = "tcp"
    from_port   = 80
    to_port     = 80
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    protocol    = "-1"
    from_port   = 0
    to_port     = 0
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = local.tags
}

# The task accepts traffic ONLY from the ALB, never directly from the
# internet, even though it runs with a public IP.
resource "aws_security_group" "task" {
  name        = "${local.name}-task"
  description = "Streamlit container; reachable only from the ALB"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "Streamlit port, from the ALB only"
    protocol        = "tcp"
    from_port       = local.container_port
    to_port         = local.container_port
    security_groups = [aws_security_group.alb.id]
  }

  # Outbound is needed to pull the image from ECR and to call the SkyWatch API.
  egress {
    protocol    = "-1"
    from_port   = 0
    to_port     = 0
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = local.tags
}

resource "aws_lb" "dashboard" {
  name               = local.name
  load_balancer_type = "application"
  internal           = false
  security_groups    = [aws_security_group.alb.id]
  subnets            = data.aws_subnets.default.ids

  tags = local.tags
}

# target_type = "ip" is REQUIRED for Fargate. The default ("instance")
# silently fails to register awsvpc tasks, which have their own ENI.
resource "aws_lb_target_group" "dashboard" {
  name        = local.name
  port        = local.container_port
  protocol    = "HTTP"
  vpc_id      = data.aws_vpc.default.id
  target_type = "ip"

  health_check {
    enabled  = true
    path     = "/_stcore/health" # Streamlit's own endpoint, not "/"
    matcher  = "200"
    interval = 30
    timeout  = 5

    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  # Streamlit runs over a websocket, so a client must keep hitting the same
  # task. Without stickiness a multi-task service would break the session.
  stickiness {
    type            = "lb_cookie"
    enabled         = true
    cookie_duration = 3600
  }

  # Let the ALB drain fast on destroy rather than waiting the 300s default.
  deregistration_delay = 30

  tags = local.tags
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.dashboard.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.dashboard.arn
  }
}
