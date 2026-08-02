# The Learner Lab denies iam:CreateRole, so LabRole is looked up and reused
# for BOTH the task execution role (pulling the image, writing logs) and the
# task role (what the app itself can call).
data "aws_iam_role" "lab_role" {
  name = "LabRole"
}

data "aws_caller_identity" "current" {}

# Default VPC and its subnets. An ALB needs at least two availability zones.
data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}
