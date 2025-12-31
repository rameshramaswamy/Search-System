import asyncio
import json
import base64
import os
import time
from rapidfuzz import fuzz
from aws_lambda_powertools import Logger, Tracer, Metrics
from aws_lambda_powertools.metrics import MetricUnit

from backend.src.voice.transcriber import StreamingTranscriber
from backend.src.voice.cleaner import TranscriptCleaner
# Sync Import for Phase 3
from backend.src.search.handler import lambda_handler as search_api_handler

logger = Logger(service="voice-api")
tracer = Tracer(service="voice-api")
metrics = Metrics(namespace="ExpertKnowledgeGraph")

VOCAB_NAME = os.environ.get("VOCABULARY_NAME")
CONFIDENCE_THRESHOLD = 0.65

transcriber = StreamingTranscriber(VOCAB_NAME)
cleaner = TranscriptCleaner()

def run_sync_search(event, context):
    return search_api_handler(event, context)

def is_search_intent(text: str) -> bool:
    """Short-circuit for non-search utterances."""
    if len(text.split()) < 2: return False
    stops = ["hello", "stop", "is this on", "cancel"]
    if text.lower() in stops: return False
    return True

@logger.inject_lambda_context
@tracer.capture_lambda_handler
@metrics.log_metrics
def lambda_handler(event, context):
    return asyncio.run(async_process(event, context))

async def async_process(event, context):
    start_time = time.time()
    
    try:
        # 1. Parse & Decode (Binary Support)
        audio_bytes = None
        user_domain = "General Finance"
        
        # Determine format from header (default mp3 for backward compat)
        content_type = event.get('headers', {}).get('Content-Type', '')
        fmt = 'ogg-opus' if 'ogg' in content_type else 'mp3'

        if event.get('isBase64Encoded', False):
            if content_type == 'application/json':
                body = json.loads(event.get('body', '{}'))
                audio_bytes = base64.b64decode(body.get('audio_base64'))
                user_domain = body.get('context', user_domain)
            else:
                # Raw Binary
                audio_bytes = base64.b64decode(event.get('body'))
        
        if not audio_bytes:
             return {"statusCode": 400, "body": "Missing Audio"}

        # 2. Transcribe (Streaming)
        try:
            result = await asyncio.wait_for(
                transcriber.transcribe(audio_bytes, format=fmt), 
                timeout=5.0
            )
        except asyncio.TimeoutError:
            return {"statusCode": 504, "body": "Voice Timeout"}
        except ValueError as ve:
             return {"statusCode": 400, "body": str(ve)}

        # 3. Confidence Gate
        if result.avg_confidence < CONFIDENCE_THRESHOLD:
            return {
                "statusCode": 422,
                "body": json.dumps({
                    "message": "Could you please repeat that?",
                    "transcript": result.text,
                    "confidence": result.avg_confidence
                })
            }

        # 4. Clean & Telemetry
        clean_text = cleaner.clean(result.text, domain_context=user_domain)
        
        # MLOps Metric: Vocab Gap
        gap_score = fuzz.ratio(result.text.lower(), clean_text.lower())
        metrics.add_metric(name="ASRSimilarityScore", unit=MetricUnit.Percent, value=gap_score)
        
        if gap_score < 75:
            logger.warning(f"Vocab Gap: '{result.text}' -> '{clean_text}'")

        # 5. Intent Gate
        if not is_search_intent(clean_text):
            return {
                "statusCode": 200,
                "body": json.dumps({"message": "Listening...", "transcript": clean_text})
            }

        # 6. Execute Search
        search_event = {"body": json.dumps({"query": clean_text})}
        search_response = run_sync_search(search_event, context)
        
        # 7. Enrich
        if search_response['statusCode'] == 200:
            body = json.loads(search_response['body'])
            body['voice_meta'] = {
                "raw": result.text,
                "clean": clean_text,
                "confidence": result.avg_confidence,
                "latency_ms": int((time.time() - start_time) * 1000)
            }
            search_response['body'] = json.dumps(body)

        return search_response

    except Exception as e:
        logger.exception("Voice Critical Error")
        return {"statusCode": 500, "body": json.dumps({"error": "Voice Service Error"})}