locals {
  name           = "skywatch-dashboard"
  container_port = 8501

  tags = {
    Project   = "SkyWatch"
    ManagedBy = "Terraform"
    Component = "dashboard"
  }
}
