resource "aws_iam_role" "sfn_role" {
  name = "${var.project_name}-sfn-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17",
    Statement = [{ Action = "sts:AssumeRole", Effect = "Allow", Principal = { Service = "states.amazonaws.com" } }]
  })
}

resource "aws_iam_policy" "sfn_invoke_policy" {
  name = "${var.project_name}-sfn-policy"
  policy = jsonencode({
    Version = "2012-10-17",
    Statement = [
      { Action = "lambda:InvokeFunction", Effect = "Allow", Resource = "*" }
    ]
  })
}

resource "aws_sfn_state_machine" "ingestion_pipeline" {
  name     = "${var.project_name}-ingestion-pipeline"
  role_arn = aws_iam_role.sfn_role.arn
  definition = templatefile("${path.module}/state_machine.asl.json", {
    extract_arn = var.extract_lambda_arn
    enrich_arn  = var.enrich_lambda_arn
    index_arn   = var.index_lambda_arn
  })
}