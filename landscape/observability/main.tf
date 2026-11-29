# Service level objectives and burn-rate alerts for the landscape's Cloud Run services (GCP-02 Phase B, item 8).
#
# Free tier: the SLOs read Cloud Run's own metrics (request count, request latency), which are not charged; an SLO has
# no price of its own. No log-based metrics here. The alerting charge in Google's tables starts on 1 September 2027,
# after this trial; alert policies are created without a notification channel unless one is given, so nothing is sent
# and nothing is paid by default. Applied by hand after the five services exist; it only reads them.
#
#   availability  the share of requests that are not server errors, over 28 days
#   latency       the share of requests answered within a threshold, over 28 days (the services whose path has no model)
#
# Each SLO gets one fast-burn alert: the error budget is being spent 10 times faster than the objective allows,
# measured over the last hour (the usual page-worthy rate).

terraform {
  required_version = ">= 1.7"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

variable "project_id" {
  type = string
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "availability_services" {
  type        = list(string)
  description = "Cloud Run services that get an availability SLO."
  default     = ["settlement-service", "reconciliation-service", "audit-ai-service", "o2c-agent-service-dev", "genai-assistant-service"]
}

variable "latency_services" {
  type        = map(number)
  description = "Cloud Run services that get a latency SLO on Cloud Run's own request metric (the non-model path) and the threshold in milliseconds. The assistant is left out: its answer waits for a language model."
  default     = { "settlement-service" = 1000 }
}

variable "user_latency_services" {
  type        = map(number)
  description = "Services whose latency SLO is measured on their own request log lines, without the scheduled maintenance call, and the threshold in milliseconds. Reconciliation's scheduler calls /jobs/scheduled every few minutes and each call takes about 2.5 seconds: on Cloud Run's own metric (which has no path label) that background work was two thirds of the requests and put the user-facing objective at -707% of its budget, although every user-facing path answered within a second (29 November 2026)."
  default     = { "reconciliation-service" = 1000 }
}

variable "availability_goal" {
  type    = number
  default = 0.99
}

variable "latency_goal" {
  type    = number
  default = 0.95
}

variable "notification_channels" {
  type        = list(string)
  description = "Existing notification channel ids to send the alerts to; empty means the alerts are visible in the console only."
  default     = []
}

locals {
  filter_base = "metric.type=\"run.googleapis.com/request_count\" resource.type=\"cloud_run_revision\""
  labels      = { landscape = "finance-ai", managed-by = "terraform" }
  services    = toset(concat(var.availability_services, keys(var.latency_services), keys(var.user_latency_services)))
}

resource "google_monitoring_custom_service" "run" {
  for_each     = local.services
  service_id   = "cr-${each.key}"
  display_name = "${each.key} (Cloud Run)"
  user_labels  = local.labels
}

resource "google_monitoring_slo" "availability" {
  for_each            = toset(var.availability_services)
  service             = google_monitoring_custom_service.run[each.key].service_id
  slo_id              = "availability"
  display_name        = "${each.key}: ${var.availability_goal * 100}% of requests are not server errors"
  goal                = var.availability_goal
  rolling_period_days = 28

  request_based_sli {
    good_total_ratio {
      good_service_filter  = join(" ", [local.filter_base, "resource.label.service_name=\"${each.key}\"", "metric.label.response_code_class!=\"5xx\""])
      total_service_filter = join(" ", [local.filter_base, "resource.label.service_name=\"${each.key}\""])
    }
  }
}

resource "google_monitoring_slo" "latency" {
  for_each            = var.latency_services
  service             = google_monitoring_custom_service.run[each.key].service_id
  slo_id              = "latency"
  display_name        = "${each.key}: ${var.latency_goal * 100}% of requests answered within ${each.value} ms"
  goal                = var.latency_goal
  rolling_period_days = 28

  request_based_sli {
    distribution_cut {
      distribution_filter = join(" ", ["metric.type=\"run.googleapis.com/request_latencies\"", "resource.type=\"cloud_run_revision\"", "resource.label.service_name=\"${each.key}\""])
      range {
        max = each.value
      }
    }
  }
}

# The request log lines each Python service writes (correlation.py): one per request with its path and milliseconds. They
# reach Cloud Logging as text with a level prefix, so the value is read with a regular expression. The scheduled
# maintenance call is left out of the measure.
resource "google_logging_metric" "request_ms" {
  for_each    = var.user_latency_services
  name        = "request_ms_${replace(each.key, "-", "_")}"
  description = "Milliseconds per request of ${each.key}, without /jobs/scheduled"
  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${each.key}\" AND textPayload:\"http_request\" AND NOT textPayload:\"/jobs/scheduled\""

  # the request line ends with the milliseconds: ..., "ms": 2286}   (no quote characters needed in the pattern)
  value_extractor = "REGEXP_EXTRACT(textPayload, \"([0-9]+)[}]$\")"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "DISTRIBUTION"
    unit        = "ms"
  }

  bucket_options {
    explicit_buckets {
      bounds = [50, 100, 250, 500, 1000, 2500, 5000, 10000]
    }
  }
}

resource "google_monitoring_slo" "latency_user" {
  for_each            = var.user_latency_services
  service             = google_monitoring_custom_service.run[each.key].service_id
  slo_id              = "latency-user"
  display_name        = "${each.key}: ${var.latency_goal * 100}% of user-facing requests answered within ${each.value} ms"
  goal                = var.latency_goal
  rolling_period_days = 28

  request_based_sli {
    distribution_cut {
      distribution_filter = join(" ", ["metric.type=\"logging.googleapis.com/user/${google_logging_metric.request_ms[each.key].name}\"", "resource.type=\"cloud_run_revision\""])
      range {
        max = each.value
      }
    }
  }
}

resource "google_monitoring_alert_policy" "availability_burn" {
  for_each     = google_monitoring_slo.availability
  display_name = "${each.key} availability: fast burn of the error budget"
  combiner     = "OR"
  user_labels  = local.labels

  conditions {
    display_name = "error budget burning 10 times too fast over 1 hour"
    condition_threshold {
      filter          = "select_slo_burn_rate(\"${each.value.name}\", \"1h\")"
      comparison      = "COMPARISON_GT"
      threshold_value = 10
      duration        = "0s"
    }
  }

  notification_channels = var.notification_channels
}

resource "google_monitoring_alert_policy" "latency_burn" {
  for_each     = merge(google_monitoring_slo.latency, google_monitoring_slo.latency_user)
  display_name = "${each.key} latency: fast burn of the error budget"
  combiner     = "OR"
  user_labels  = local.labels

  conditions {
    display_name = "error budget burning 10 times too fast over 1 hour"
    condition_threshold {
      filter          = "select_slo_burn_rate(\"${each.value.name}\", \"1h\")"
      comparison      = "COMPARISON_GT"
      threshold_value = 10
      duration        = "0s"
    }
  }

  notification_channels = var.notification_channels
}

output "slos" {
  value = merge(
    { for k, v in google_monitoring_slo.availability : "${k}/availability" => v.goal },
    { for k, v in google_monitoring_slo.latency : "${k}/latency" => v.goal },
    { for k, v in google_monitoring_slo.latency_user : "${k}/latency-user" => v.goal },
  )
}

# ---- log-based metrics from the assistant's one JSON line per answer (services/assistant.py `_record`) ----
# answers by outcome: how many ended COMPLETED, REFUSED, NOT_FOUND..., and how many were answered by the deterministic
# fallback instead of the model ("degraded"): the rate that tells whether the free-tier model is doing the work.
resource "google_logging_metric" "assistant_answers" {
  name        = "assistant_answers"
  description = "Answers of genai-assistant-service by status, intent, degraded (fallback) and who read the intent"
  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"genai-assistant-service\" AND jsonPayload.event=\"assistant_answer\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
    labels {
      key         = "status"
      value_type  = "STRING"
      description = "COMPLETED, REFUSED, NOT_FOUND, AWAITING_APPROVAL..."
    }
    labels {
      key         = "intent"
      value_type  = "STRING"
      description = "INVESTIGATE, EXPLAIN, PROPOSE, POLICY, UNSUPPORTED"
    }
    labels {
      key         = "degraded"
      value_type  = "STRING"
      description = "true when the deterministic fallback replaced the model"
    }
    labels {
      key         = "intent_by"
      value_type  = "STRING"
      description = "rules or model"
    }
  }

  label_extractors = {
    status    = "EXTRACT(jsonPayload.status)"
    intent    = "EXTRACT(jsonPayload.intent)"
    degraded  = "EXTRACT(jsonPayload.degraded)"
    intent_by = "EXTRACT(jsonPayload.intent_by)"
  }
}

# tokens the model used per answered request (provider-reported, or the framework's estimate)
resource "google_logging_metric" "assistant_tokens" {
  name            = "assistant_tokens"
  description     = "Tokens used per answered request of genai-assistant-service"
  filter          = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"genai-assistant-service\" AND jsonPayload.event=\"assistant_answer\""
  value_extractor = "EXTRACT(jsonPayload.tokens)"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "DISTRIBUTION"
    unit        = "1"
  }

  bucket_options {
    exponential_buckets {
      num_finite_buckets = 12
      growth_factor      = 2
      scale              = 50
    }
  }
}
