import os
from aws_lambda_powertools import Logger, Tracer, Metrics

# Initialize Observability tools once
logger = Logger(service="expert-graph")
tracer = Tracer(service="expert-graph")
metrics = Metrics(namespace="ExpertSearchPlatform")

class AppConfig:
    OPENSEARCH_HOST = os.environ.get("OPENSEARCH_HOST")
    REGION = os.environ.get("AWS_REGION", "us-east-1")
    BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "anthropic.claude-3-5-sonnet-20240620-v1:0")
    INDEX_NAME = "expert-graph-v1"