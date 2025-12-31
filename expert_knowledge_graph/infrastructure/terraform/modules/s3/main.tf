resource "aws_s3_bucket" "raw_docs" {
  bucket = "${var.project_name}-raw-documents-${var.account_id}"
}

resource "aws_s3_bucket_server_side_encryption_configuration" "enc" {
  bucket = aws_s3_bucket.raw_docs.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = var.kms_key_arn
    }
  }
}

# Dead Letter Queue for failed S3 events
resource "aws_sqs_queue" "dlq" {
  name = "${var.project_name}-ingest-dlq"
  kms_master_key_id = var.kms_key_arn
}

resource "aws_sqs_queue" "ingestion_queue" {
  name                       = "${var.project_name}-ingestion-queue"
  visibility_timeout_seconds = 300 # Must be > Lambda timeout
  kms_master_key_id          = var.kms_key_arn
  
  # Dead Letter Queue logic integrated
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}

# S3 Event Notification sends to SQS, not Lambda directly
resource "aws_s3_bucket_notification" "bucket_notification" {
  bucket = aws_s3_bucket.raw_docs.id

  queue {
    queue_arn     = aws_sqs_queue.ingestion_queue.arn
    events        = ["s3:ObjectCreated:*"]
    filter_suffix = ".pdf"
  }
}

resource "aws_sqs_queue_policy" "allow_s3" {
  queue_url = aws_sqs_queue.ingestion_queue.id
  policy    = data.aws_iam_policy_document.sqs_policy.json
}

resource "aws_s3_bucket_lifecycle_configuration" "bucket_lifecycle" {
  bucket = aws_s3_bucket.raw_docs.id

  rule {
    id     = "MoveRawToIA"
    status = "Enabled"

    filter {
      prefix = "" # Apply to all
    }

    # Transition to Standard-IA (Infrequent Access) after 30 days
    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    # Archive to Glacier after 90 days (Compliance Hold)
    transition {
      days          = 90
      storage_class = "GLACIER"
    }
  }
}