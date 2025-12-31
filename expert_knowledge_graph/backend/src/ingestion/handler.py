import boto3
import json
import urllib.parse
from aws_lambda_powertools.utilities.typing import LambdaContext
from aws_lambda_powertools.utilities.data_classes import SQSEvent
from aws_lambda_powertools.utilities.batch import BatchProcessor, EventType, process_partial_response
from backend.src.extraction.service import BedrockExtractor, DocumentProcessor
from backend.src.indexing.service import OpenSearchIndexer
from backend.src.shared.utils import logger, tracer, metrics

s3_client = boto3.client('s3')
extractor = BedrockExtractor()
doc_processor = DocumentProcessor()
indexer = OpenSearchIndexer()
processor = BatchProcessor(event_type=EventType.SQS)


def save_intermediate_json(bucket: str, original_key: str, data: dict):
    """
    OPTIMIZATION: Store the extraction result permanently in S3.
    Allows re-indexing without paying for Bedrock again.
    """
    # map 'raw_uploads/resume.pdf' -> 'processed_json/resume.json'
    base_name = os.path.basename(original_key)
    file_name = os.path.splitext(base_name)[0]
    new_key = f"processed_json/{file_name}.json"
    
    s3_client.put_object(
        Bucket=bucket,
        Key=new_key,
        Body=json.dumps(data, default=str), # Handle date serialization
        ContentType='application/json'
    )
    logger.info(f"Saved intermediate JSON to {new_key}")
    
def record_handler(record):
    """
    Process a single SQS record containing an S3 event.
    """
    # Parse S3 Event from SQS Body
    s3_event = json.loads(record.body)
    
    # Handle Test Events
    if 'Event' in s3_event and s3_event['Event'] == 's3:TestEvent':
        return "Test Event Ignored"

    for s3_record in s3_event.get('Records', []):
        bucket_name = s3_record['s3']['bucket']['name']
        object_key = urllib.parse.unquote_plus(s3_record['s3']['object']['key'])
        
        logger.info(f"Processing: {object_key}")

        # 1. Fetch & Hash (Idempotency)
        response = s3_client.get_object(Bucket=bucket_name, Key=object_key)
        file_content = response['Body'].read()
        doc_id = doc_processor.generate_doc_id(file_content)

        # 2. Check if exists (Optimization: Skip expensive LLM if indexed)
        # Note: In a real update scenario, you might want to overwrite. 
        # For now, we assume immutable content.
        if indexer.exists(doc_id):
           logger.info(f"Document {doc_id} already exists. Skipping.")
           continue

        # 3. Extract & Index
        file_ext = object_key.split('.')[-1]
        # 2. Extract (Expensive Step)
        raw_text = doc_processor.extract_text(file_content, file_ext)
        structured_data = extractor.extract(raw_text)
        
        # Add Metadata
        structured_data['_metadata'] = {
            "source_bucket": bucket_name,
            "source_key": object_key,
            "doc_id": doc_id,
            "extraction_model": AppConfig.BEDROCK_MODEL_ID,
            "version": "1.0"
        }

        # 3. OPTIMIZATION: Save to S3 (Durability Layer)
        # We use the SAME bucket but a different prefix for simplicity in Phase 1
        save_intermediate_json(bucket_name, object_key, structured_data)

        # 4. Index to OpenSearch (Search Layer)
        indexer.index_document(doc_id, structured_data)
        metrics.add_metric(name="DocumentsProcessed", unit="Count", value=1)

@logger.inject_lambda_context
@tracer.capture_lambda_handler
@metrics.log_metrics
def lambda_handler(event, context: LambdaContext):
    """
    SQS Batch Handler.
    If one record fails, BatchProcessor handles partial failures 
    so the batch isn't entirely retried, only the failed item.
    """
    return process_partial_response(
        event=event,
        record_handler=record_handler,
        processor=processor,
        context=context
    )