resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = "${var.project_name}-OpsBoard"

  dashboard_body = jsonencode({
    widgets = [
      {
        "type": "metric",
        "x": 0, "y": 0, "width": 12, "height": 6,
        "properties": {
          "metrics": [
            [ "ExpertKnowledgeGraph", "SuccessfulIngestion", { "stat": "Sum", "period": 300 } ],
            [ ".", "FailedIngestion", { "stat": "Sum", "period": 300, "color": "#d13212" } ]
          ],
          "view": "timeSeries",
          "stacked": false,
          "region": var.region,
          "title": "Ingestion Pipeline Health"
        }
      },
      {
        "type": "metric",
        "x": 12, "y": 0, "width": 12, "height": 6,
        "properties": {
          "metrics": [
            [ "ExpertKnowledgeGraph", "ASRSimilarityScore", { "stat": "Average", "period": 300 } ]
          ],
          "view": "timeSeries",
          "region": var.region,
          "title": "Voice Accuracy (ASR vs LLM Cleaned)",
          "yAxis": { "left": { "min": 0, "max": 100 } }
        }
      },
      {
        "type": "metric",
        "x": 0, "y": 6, "width": 12, "height": 6,
        "properties": {
          "metrics": [
            [ "ExpertKnowledgeGraph", "RegistryMissCount", { "stat": "Sum", "period": 3600 } ]
          ],
          "view": "bar",
          "region": var.region,
          "title": "Registry Misses (New Companies to Add)"
        }
      },
      {
        "type": "metric",
        "x": 12, "y": 6, "width": 12, "height": 6,
        "properties": {
          "metrics": [
            [ "ExpertKnowledgeGraph", "RelaxedQueryTriggered", { "stat": "Sum", "period": 300 } ]
          ],
          "view": "timeSeries",
          "region": var.region,
          "title": "Zero Result Fallbacks (Relaxation)"
        }
      }
    ]
  })
}