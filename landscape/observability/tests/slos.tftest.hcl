mock_provider "google" {}

variables {
  project_id = "p"
}

run "an_availability_slo_per_service_and_a_latency_slo_for_the_non_model_path" {
  command = plan
  assert {
    condition     = length(google_monitoring_slo.availability) == 5
    error_message = "one availability SLO for each of the five services"
  }
  assert {
    condition     = toset(keys(google_monitoring_slo.latency)) == toset(["settlement-service"]) && toset(keys(google_monitoring_slo.latency_user)) == toset(["reconciliation-service"])
    error_message = "latency SLOs only where no model is in the path; reconciliation's is measured on user-facing requests only"
  }
  assert {
    condition     = !contains(keys(google_monitoring_slo.latency), "genai-assistant-service")
    error_message = "the assistant's latency depends on a language model and has no latency SLO"
  }
}

run "reconciliations_latency_slo_excludes_the_scheduled_call" {
  command = plan
  assert {
    condition     = strcontains(google_logging_metric.request_ms["reconciliation-service"].filter, "NOT textPayload:\"/jobs/scheduled\"")
    error_message = "the scheduled maintenance call must not count toward the user-facing latency objective"
  }
  assert {
    condition     = google_monitoring_slo.latency_user["reconciliation-service"].slo_id == "latency-user"
    error_message = "a new slo id, so the old objective can be destroyed in the same apply"
  }
}

run "every_slo_has_a_fast_burn_alert_and_no_channel_by_default" {
  command = plan
  assert {
    condition     = length(google_monitoring_alert_policy.availability_burn) == 5 && length(google_monitoring_alert_policy.latency_burn) == 2
    error_message = "one burn-rate alert per SLO"
  }
  assert {
    condition     = length(google_monitoring_alert_policy.availability_burn["settlement-service"].notification_channels) == 0
    error_message = "no notification channel unless one is given"
  }
}

run "the_assistants_answers_and_tokens_are_log_based_metrics" {
  command = plan
  assert {
    condition     = google_logging_metric.assistant_answers.label_extractors["degraded"] == "EXTRACT(jsonPayload.degraded)"
    error_message = "the degraded (fallback) rate is a label of the answers metric"
  }
  assert {
    condition     = google_logging_metric.assistant_tokens.value_extractor == "EXTRACT(jsonPayload.tokens)"
    error_message = "tokens come from the assistant's answer line"
  }
  assert {
    condition     = strcontains(google_logging_metric.assistant_answers.filter, "genai-assistant-service")
    error_message = "the metrics read only the assistant's own lines"
  }
}
