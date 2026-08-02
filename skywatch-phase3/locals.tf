locals {
  project        = "skywatch"
  archive_bucket = "${local.project}-archive-${data.aws_caller_identity.current.account_id}"

  tags = {
    Project   = "SkyWatch"
    ManagedBy = "Terraform"
    Phase     = "3-pipeline"
  }
}
