resource "aws_opensearch_domain" "expert_graph" {
  domain_name    = "${var.project_name}-domain"
  engine_version = "OpenSearch_2.11"

  cluster_config {
    instance_type          = var.instance_type # e.g., r6g.large.search
    instance_count         = var.instance_count
    zone_awareness_enabled = true
  }

  vpc_options {
    subnet_ids         = var.private_subnet_ids
    security_group_ids = [aws_security_group.os_sg.id]
  }

  ebs_options {
    ebs_enabled = true
    volume_size = 20
    volume_type = "gp3"
  }

  encrypt_at_rest { enabled = true }
  node_to_node_encryption { enabled = true }
  
  # Access Policy will be scoped to the Lambda Role ARN later
  access_policies = data.aws_iam_policy_document.os_policy.json
}