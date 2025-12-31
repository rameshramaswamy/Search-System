resource "aws_iam_role" "ingestion_lambda_role" {
  name = "${var.project_name}-ingestion-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17",
    Statement = [{ Action = "sts:AssumeRole", Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" } }]
  })
}

resource "aws_iam_policy" "lambda_policy" {
  name = "${var.project_name}-policy"
  policy = jsonencode({
    Version = "2012-10-17",
    Statement = [
      # S3 Read
      { Action = ["s3:GetObject"], Effect = "Allow", Resource = "${var.s3_bucket_arn}/*" },
      # Bedrock Invoke
      { Action = ["bedrock:InvokeModel"], Effect = "Allow", Resource = "*" }, # Scope to specific model ARN in prod
      # OpenSearch Write
      { Action = ["es:ESHttpPost", "es:ESHttpPut"], Effect = "Allow", Resource = "${var.opensearch_arn}/*" },
      # Networking (for VPC)
      { Action = ["ec2:CreateNetworkInterface", "ec2:DeleteNetworkInterface", "ec2:DescribeNetworkInterfaces"], Effect = "Allow", Resource = "*" },
      {
        Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"],
        Effect = "Allow",
        Resource = var.sqs_queue_arn
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "xray_write" {
  role       = aws_iam_role.lambda_exec.name
  policy_arn = "arn:aws:iam::aws:policy/AWSXRayDaemonWriteAccess"
}