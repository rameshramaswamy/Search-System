resource "aws_lambda_function" "this" {
  # ... existing config ...
  
  tracing_config {
    mode = "Active"
  }
}