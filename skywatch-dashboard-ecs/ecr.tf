# The image registry. This must exist and CONTAIN AN IMAGE before the ECS
# service is created, which is why the README applies this resource on its
# own first (terraform apply -target=aws_ecr_repository.dashboard).
resource "aws_ecr_repository" "dashboard" {
  name         = "skywatch-dashboard"
  force_delete = true # lab convenience: destroy works with images present

  image_scanning_configuration {
    scan_on_push = false
  }

  tags = local.tags
}

# Keep only the last few images so the repo cannot grow unbounded.
resource "aws_ecr_lifecycle_policy" "dashboard" {
  repository = aws_ecr_repository.dashboard.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep only the 3 most recent images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 3
      }
      action = { type = "expire" }
    }]
  })
}
