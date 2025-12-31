import boto3
import json
import os
import urllib.parse
from aws_lambda_powertools import Logger, Tracer, Metrics
from aws_lambda_powertools.utilities.typing import LambdaContext
from aws_lambda_powertools.utilities.data_classes import SQSEvent, event_source

# Initialize Observability
logger = Logger(service="ingestion-trigger")
tracer = Tracer(service="ingestion-trigger")
metrics = Metrics(namespace="ExpertKnowledgeGraph")

# Clients
sfn_client = boto3.client('stepfunctions')
STATE_MACHINE_ARN = os.environ.get('STATE_MACHINE_ARN')

@logger.inject_lambda_context(log_event=True)
@tracer.capture_lambda_handler
@metrics.log_metrics
@event_source(data_class=SQSEvent)
def lambda_handler(event: SQSEvent, context: LambdaContext):
    """
    OPTIMIZED TRIGGER:
    1. Consumes SQS Batch (S3 Event Notifications).
    2. Extracts Bucket/Key.
    3. Triggers Step Function with "Pass-by-Reference" payload.
    """
    
    if not STATE_MACHINE_ARN:
        logger.error("STATE_MACHINE_ARN is not defined")
        raise ValueError("Missing Configuration")

    successful_triggers = 0
    failed_triggers = 0

    for record in event.records:
        try:
            # SQS Body contains the S3 Event Notification
            body = json.loads(record.body)
            
            # Handle S3 Test Events
            if 'Event' in body and body['Event'] == 's3:TestEvent':
                logger.info("Skipping S3 Test Event")
                continue

            # Iterate over S3 Records inside the SQS message
            if 'Records' in body:
                for s3_record in body['Records']:
                    bucket_name = s3_record['s3']['bucket']['name']
                    object_key = urllib.parse.unquote_plus(s3_record['s3']['object']['key'])

                    # Prepare Input for Step Function (Pass-by-Reference)
                    # We pass the Raw Document location. 
                    # The First Step of SFN (Extraction) will read this.
                    sfn_input = {
                        "bucket": bucket_name,
                        "key": object_key,
                        "ingest_id": record.message_id,
                        "timestamp": record.attributes.get('ApproximateFirstReceiveTimestamp')
                    }

                    # Start Execution
                    # Use a deterministic name to prevent duplicate executions for the same SQS message
                    exec_name = f"ingest-{record.message_id}-{hash(object_key)}"[:80]
                    
                    sfn_client.start_execution(
                        stateMachineArn=STATE_MACHINE_ARN,
                        name=exec_name,
                        input=json.dumps(sfn_input)
                    )
                    
                    logger.info(f"Triggered SFN for {object_key}", extra={"execution_name": exec_name})
                    successful_triggers += 1

        except Exception as e:
            logger.exception("Failed to process SQS record")
            failed_triggers += 1
            # We raise to ensure SQS logic handles the batch failure (DLQ routing)
            raise e

    metrics.add_metric(name="SFNTriggersStarted", unit="Count", value=successful_triggers)
    metrics.add_metric(name="SFNTriggersFailed", unit="Count", value=failed_triggers)

    return {"status": "processed", "count": successful_triggers}