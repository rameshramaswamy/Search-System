resource "aws_s3_bucket" "audio_upload" {
  bucket = "${var.project_name}-voice-input-${var.account_id}"
  # Auto-delete audio after 1 day to save cost/compliance
  lifecycle_rule {
    id      = "cleanup"
    enabled = true
    expiration {
      days = 1
    }
  }
}

resource "aws_transcribe_vocabulary" "finance_vocab" {
  vocabulary_name = "${var.project_name}-finance-vocab"
  language_code   = "en-US"
  
  # In a real pipeline, we upload the file to S3 first
  vocabulary_file_uri = "s3://${aws_s3_bucket.audio_upload.bucket}/vocab/finance_tech_vocab.csv"
  
  tags = {
    Domain = "Finance"
  }
}

output "bucket_name" {
  value = aws_s3_bucket.audio_upload.bucket
}

output "vocabulary_name" {
  value = aws_transcribe_vocabulary.finance_vocab.vocabulary_name
}