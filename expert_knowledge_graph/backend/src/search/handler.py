import json
import boto3
import re
from typing import List, Dict, Any
from opensearchpy import OpenSearch, RequestsHttpConnection, AWSV4SignerAuth
from aws_lambda_powertools import Logger, Tracer, Metrics
from aws_lambda_powertools.metrics import MetricUnit

# Internal Modules
from backend.src.search.intent import QueryResolver
from backend.src.planning.generator import OpenSearchQueryPlanner
from backend.src.shared.utils import AppConfig

# Observability
logger = Logger(service="search-api")
tracer = Tracer(service="search-api")
metrics = Metrics(namespace="ExpertKnowledgeGraph")

# Clients
resolver = QueryResolver()
credentials = boto3.Session().get_credentials()
auth = AWSV4SignerAuth(credentials, AppConfig.REGION, "es")
os_client = OpenSearch(
    hosts=[{'host': AppConfig.OPENSEARCH_HOST, 'port': 443}],
    http_auth=auth,
    use_ssl=True,
    verify_certs=True,
    connection_class=RequestsHttpConnection
)
# Inject OS client into planner for validation loop
planner = OpenSearchQueryPlanner(os_client)
bedrock = boto3.client('bedrock-runtime', region_name=AppConfig.REGION)

def extract_evidence(hit: Dict) -> List[str]:
    """
    OPTIMIZATION: Parses complex nested inner_hits to find the 'Smoking Gun' evidence.
    """
    evidence = []
    try:
        if 'inner_hits' in hit:
            # Iterate through all inner hit groups (e.g. 'evidence', 'company_match')
            for key in hit['inner_hits']:
                hits_list = hit['inner_hits'][key]['hits']['hits']
                for inner in hits_list:
                    source = inner.get('_source', {})
                    
                    # 1. Direct Vector Match on Bullet
                    if 'text' in source:
                        evidence.append(source['text'])
                    
                    # 2. Metadata Match (Company/Title)
                    elif 'company_canonical' in source:
                        comp = source['company_canonical'].get('name', 'Unknown')
                        title = source.get('title_normalized', 'Role')
                        evidence.append(f"Confirmed Role: {title} at {comp}")
                        
    except Exception as e:
        logger.warning(f"Evidence extraction warning: {e}")
        
    return list(set(evidence))[:5] # Return top 5 unique proofs

def llm_rerank(user_query: str, candidates: List[Dict]) -> List[Dict]:
    """
    OPTIMIZATION: Analyst-Level Reranking.
    Asks Claude 3.5 Sonnet to re-order the Top 10 based on nuance.
    """
    if not candidates:
        return []
        
    logger.info("Triggering LLM Reranking for Top 10")
    
    # Minimize context to save tokens/latency
    context_str = ""
    for idx, c in enumerate(candidates):
        proofs = " | ".join(c['evidence'][:2])
        context_str += f"[{idx}] {c['name']}: {c['summary'][:150]}... (Evidence: {proofs})\n"

    prompt = f"""
    Role: Senior Investment Recruiter.
    Task: Rank these candidates for the query: "{user_query}".
    Criteria: Prioritize specific, demonstrated evidence over generic titles.
    
    Candidates:
    {context_str}
    
    Output: JSON List of Indices only. Example: [2, 0, 1]
    """

    try:
        response = bedrock.converse(
            modelId="anthropic.claude-3-5-sonnet-20240620-v1:0",
            messages=[{"role": "user", "content": [{"text": prompt}]}]
        )
        content = response['output']['message']['content'][0]['text']
        
        # Extract JSON array
        match = re.search(r'\[.*\]', content, re.DOTALL)
        if match:
            indices = json.loads(match.group())
            reranked = []
            seen = set()
            for i in indices:
                if i < len(candidates) and i not in seen:
                    cand = candidates[i]
                    cand['ai_rank'] = len(reranked) + 1
                    reranked.append(cand)
                    seen.add(i)
            
            # Append leftovers
            for i, c in enumerate(candidates):
                if i not in seen:
                    reranked.append(c)
            return reranked

    except Exception as e:
        logger.error(f"Reranking failed: {e}")
        return candidates # Fail open (return original order)

@logger.inject_lambda_context
@tracer.capture_lambda_handler
@metrics.log_metrics
def lambda_handler(event, context):
    """
    POST /search
    Payload: { "query": "VP Engineering Uber scaling" }
    """
    try:
        body = json.loads(event.get('body', '{}'))
        user_query = body.get('query')
        if not user_query:
            return {"statusCode": 400, "body": "Missing query"}

        # 1. Resolve & Expand (Synonyms + Entity IDs)
        ctx = resolver.resolve(user_query)
        logger.info(f"Intent Resolved: {ctx.expanded_query}", extra={"entities": ctx.resolved_companies})

        # 2. Plan (Self-Healing DSL)
        dsl = planner.generate_verified_dsl(ctx)

        # 3. Execute Search
        response = os_client.search(index="expert-graph-v2", body=dsl)
        total_hits = response['hits']['total']['value']
        is_relaxed = False

        # 4. OPTIMIZATION: Adaptive Relaxation
        if total_hits == 0:
            logger.info("Zero results. Relaxing constraints.")
            metrics.add_metric(name="RelaxedQueryTriggered", unit=MetricUnit.Count, value=1)
            
            relaxed_dsl = planner.generate_relaxed_dsl(ctx, dsl)
            response = os_client.search(index="expert-graph-v2", body=relaxed_dsl)
            is_relaxed = True

        # 5. Format & Score Boosting
        raw_candidates = []
        for hit in response['hits']['hits']:
            evidence = extract_evidence(hit)
            
            # Heuristic Boost: More evidence = higher confidence
            # Base score + (0.05 * distinct_evidence_count)
            boosted_score = hit['_score'] * (1 + (0.05 * len(evidence)))
            
            raw_candidates.append({
                "expert_id": hit['_source'].get('expert_id'),
                "name": hit['_source'].get('full_name'),
                "summary": hit['_source'].get('summary'),
                "base_score": hit['_score'],
                "final_score": boosted_score,
                "evidence": evidence
            })

        # Sort by Boosted Score
        raw_candidates.sort(key=lambda x: x['final_score'], reverse=True)

        # 6. OPTIMIZATION: LLM Reranking (Top 10 only)
        # Only rerank if we have high-confidence results (not relaxed) to save cost
        final_candidates = raw_candidates
        if raw_candidates and not is_relaxed:
            top_slice = raw_candidates[:10]
            rest_slice = raw_candidates[10:]
            reranked_top = llm_rerank(user_query, top_slice)
            final_candidates = reranked_top + rest_slice

        return {
            "statusCode": 200,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps({
                "meta": {
                    "interpreted_query": ctx.expanded_query,
                    "filters": ctx.resolved_companies,
                    "is_relaxed": is_relaxed,
                    "total_found": len(final_candidates)
                },
                "candidates": final_candidates[:50] # Pagination handled by client usually
            })
        }

    except Exception as e:
        logger.exception("Search Pipeline Error")
        return {"statusCode": 500, "body": json.dumps({"error": "Internal Server Error"})}