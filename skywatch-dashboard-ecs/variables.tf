variable "api_base_url" {
  description = "SkyWatch analytics API base URL. Leave empty and the dashboard starts in demo mode."
  type        = string
  default     = ""
}

variable "image_tag" {
  description = "Tag of the image pushed to ECR."
  type        = string
  default     = "latest"
}

variable "desired_count" {
  description = "How many tasks to run. One is plenty for a demo; the ALB still round-robins if raised."
  type        = number
  default     = 1
}
