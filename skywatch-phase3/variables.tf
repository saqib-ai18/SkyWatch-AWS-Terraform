variable "schedule_expression" {
  description = "How often the poller runs. rate(5 minutes) keeps well inside source rate limits."
  type        = string
  default     = "rate(5 minutes)"
}

variable "alert_email" {
  description = "Optional. If set, subscribes this address to the SNS alert topic. AWS sends a confirmation email you must click."
  type        = string
  default     = ""
}

variable "ttl_days" {
  description = "Days before a DynamoDB row self-deletes via TTL. Keeps the table bounded."
  type        = number
  default     = 7
}
