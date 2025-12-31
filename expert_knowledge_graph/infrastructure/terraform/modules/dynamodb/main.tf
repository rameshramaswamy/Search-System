resource "aws_dynamodb_table" "registry" {
  name           = "${var.project_name}-registry"
  billing_mode   = "PAY_PER_REQUEST"
  hash_key       = "pk" # Partition Key: REGISTRY#TYPE (e.g., COMP, ROLE)
  range_key      = "sk" # Sort Key: NORMALIZED_NAME (e.g., AMAZON)

  attribute {
    name = "pk"
    type = "S"
  }

  attribute {
    name = "sk"
    type = "S"
  }

  # Encryption is mandatory for Enterprise
  server_side_encryption {
    enabled = true
  }

  tags = {
    Environment = var.environment
    Purpose     = "CanonicalEntityStore"
  }
}

output "table_name" {
  value = aws_dynamodb_table.registry.name
}
output "table_arn" {
  value = aws_dynamodb_table.registry.arn
}