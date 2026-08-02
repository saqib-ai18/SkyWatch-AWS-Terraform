# Read-only lookups. The Learner Lab denies iam:CreateRole, so no
# aws_iam_role resource exists anywhere in this project.
data "aws_iam_role" "lab_role" {
  name = "LabRole"
}

data "aws_caller_identity" "current" {}
