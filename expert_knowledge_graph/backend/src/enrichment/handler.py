import boto3
import json
import gzip
import os
import time
from aws_lambda_powertools import Logger, Tracer, Metrics
from aws_lambda_powertools.metrics import MetricUnit
from backend.src.registry.client import RegistryClient
from backend.src.enrichment.resolver import EntityResolver
from backend.src.enrichment.date_utils import normalize_date

# Initialize Observability
logger = Logger(service="enrichment-service")
tracer = Tracer(service="enrichment-service")
metrics = Metrics(namespace="ExpertKnowledgeGraph")

# Initialize Infrastructure Clients (Outside Handler for Warm Start)
s3 = boto3.client('s3')
registry_table = os.environ.get("REGISTRY_TABLE_NAME")
# Assuming RegistryClient handles the 'BatchGetItem' logic and caching
reg_client = RegistryClient(registry_table) 
resolver = EntityResolver(reg_client)

def s3_state_wrapper(event, logic_function):
    """
    OPTIMIZATION: S3 State Pattern + Compression
    Handles reading large JSON from S3, running logic, and writing compressed result back.
    """
    bucket = event.get('bucket')
    input_key = event.get('key')
    
    logger.info(f"Reading state from s3://{bucket}/{input_key}")

    # 1. Read & Decompress
    try:
        obj = s3.get_object(Bucket=bucket, Key=input_key)
        body_content = obj['Body'].read()
        
        # Auto-detect Gzip
        if input_key.endswith('.gz') or body_content[:2] == b'\x1f\x8b':
            data = json.loads(gzip.decompress(body_content))
        else:
            data = json.loads(body_content)
            
    except Exception as e:
        logger.error(f"Failed to read/parse S3 object: {e}")
        raise e

    # 2. Execute Business Logic (The Enrichment)
    processed_data = logic_function(data)

    # 3. Compress & Write (Pass-by-Reference Update)
    # Move from processed_json/ -> enriched_json/
    output_key = input_key.replace("processed_json", "enriched_json")
    if "enriched_json" not in output_key:
         # Fallback if path structure is different
         output_key = f"enriched_json/{os.path.basename(input_key)}"
    
    # Ensure .gz extension
    if not output_key.endswith('.gz'):
        output_key += ".gz"

    compressed_body = gzip.compress(json.dumps(processed_data).encode('utf-8'))

    s3.put_object(
        Bucket=bucket,
        Key=output_key,
        Body=compressed_body,
        ContentType='application/json',
        ContentEncoding='gzip'
    )
    
    logger.info(f"State saved to s3://{bucket}/{output_key}")
    
    # Return pointer for the next Step Function task (Indexing)
    return {"bucket": bucket, "key": output_key}

def enrich_profile(profile: dict) -> dict:
    """
    Core Logic: Dates, Batched Entity Resolution, and Metrics.
    """
    start_time = time.time()
    
    # 1. OPTIMIZATION: Batch Lookup (Pre-fetch)
    # Collect all raw company names to solve N+1 Problem
    raw_companies = []
    if 'roles' in profile:
        raw_companies = [r.get('company_raw') for r in profile['roles'] if r.get('company_raw')]
    
    # Fetch known aliases in one DB call
    batch_map = reg_client.batch_lookup_aliases("COMPANY", raw_companies)
    
    miss_count = 0
    resolved_count = 0

    # 2. Iterate and Enrich
    if 'roles' in profile:
        for role in profile['roles']:
            # A. Date Normalization (Regex Optimized)
            role['start_date_iso'] = normalize_date(role.get('start_date'))
            role['end_date_iso'] = normalize_date(role.get('end_date'))

            # B. Company Resolution
            comp_raw = role.get('company_raw', '').strip()
            norm_key = comp_raw.lower()

            if norm_key in batch_map:
                # Cache Hit (Batch)
                role['company_canonical'] = {
                    "id": batch_map[norm_key],
                    "name": comp_raw, # In prod, could fetch display name
                    "method": "BATCH_EXACT",
                    "score": 100.0
                }
                resolved_count += 1
            else:
                # Cache Miss -> Fuzzy Resolver
                resolution = resolver.resolve_company(comp_raw)
                role['company_canonical'] = resolution
                
                if resolution['method'] == 'FAILED':
                    miss_count += 1
                    # OPTIMIZATION: Learning Loop
                    # Log structured data for CloudWatch Insights to find gaps in registry
                    logger.info(f"Registry Miss: {comp_raw}", extra={"missed_entity": comp_raw})
                else:
                    resolved_count += 1

    # 3. Add Metadata / Audit Trail
    profile['enrichment_metadata'] = {
        "version": "2.1.0",
        "processed_at_ms": int(time.time() * 1000),
        "latency_ms": int((time.time() - start_time) * 1000),
        "resolution_stats": {
            "resolved": resolved_count,
            "missed": miss_count
        }
    }

    metrics.add_metric(name="EntitiesResolved", unit=MetricUnit.Count, value=resolved_count)
    metrics.add_metric(name="RegistryMisses", unit=MetricUnit.Count, value=miss_count)

    return profile

@logger.inject_lambda_context
@tracer.capture_lambda_handler
@metrics.log_metrics
def lambda_handler(event, context):
    """
    Entry point. Wraps logic with S3 State handling.
    """
    return s3_state_wrapper(event, enrich_profile)