module "dependencies_layer" {
  source            = "../../modules/layer"
  project_name      = var.project_name
  requirements_path = "${path.root}/../../../requirements.txt"
}

resource "aws_lambda_function" "ingestion_lambda" {
  # ... existing config ...
  
  # OPTIMIZATION: Attach the Layer
  layers = [module.dependencies_layer.layer_arn]
  
  # Environment Config
  environment {
    variables = {
      OPENSEARCH_HOST = module.opensearch.endpoint
      # ...
    }
  }
}