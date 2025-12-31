variable "api_gateway_arn" {}

# 1. Cognito User Pool (Identity Store)
resource "aws_cognito_user_pool" "pool" {
  name = "${var.project_name}-users"
  
  password_policy {
    minimum_length    = 12
    require_lowercase = true
    require_numbers   = true
    require_symbols   = true
    require_uppercase = true
  }

  mfa_configuration = "OPTIONAL"
}

resource "aws_cognito_user_pool_client" "client" {
  name = "${var.project_name}-app-client"
  user_pool_id = aws_cognito_user_pool.pool.id
  generate_secret = false # True for backend-to-backend
  explicit_auth_flows = ["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
}

# 2. AWS WAF (Web Application Firewall)
resource "aws_wafv2_web_acl" "api_protection" {
  name        = "${var.project_name}-waf"
  scope       = "REGIONAL"
  description = "Protects Search API from throttling and exploits"
  default_action { allow {} }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "APIWAFMetrics"
    sampled_requests_enabled   = true
  }

  # Rule: Rate Limit (Throttling) - Max 1000 requests per 5 mins per IP
  rule {
    name     = "RateLimit"
    priority = 1
    action { block {} }
    statement {
      rate_based_statement {
        limit = 1000
        aggregate_key_type = "IP"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "RateLimit"
      sampled_requests_enabled   = true
    }
  }

  # Rule: AWS Managed Rules (Common Threats)
  rule {
    name     = "AWSManagedRulesCommonRuleSet"
    priority = 2
    override_action { none {} }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "CommonThreats"
      sampled_requests_enabled   = true
    }
  }
}

# Association: WAF -> API Gateway
resource "aws_wafv2_web_acl_association" "api_assoc" {
  resource_arn = var.api_gateway_arn
  web_acl_arn  = aws_wafv2_web_acl.api_protection.arn
}