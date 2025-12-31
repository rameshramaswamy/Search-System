import boto3
import json
import hashlib
import time
from datetime import datetime
from typing import Dict, Any, Optional
from opensearchpy import OpenSearch
from backend.src.shared.utils import logger, AppConfig
from backend.src.search.intent import ResolvedQueryContext
from backend.src.shared.prompts import PromptRegistry  # Assumed from previous step

class OpenSearchQueryPlanner:
    def __init__(self, os_client: OpenSearch):
        self.bedrock = boto3.client('bedrock-runtime', region_name=AppConfig.REGION)
        self.dynamodb = boto3.resource('dynamodb', region_name=AppConfig.REGION)
        self.cache_table = self.dynamodb.Table(f"{AppConfig.PROJECT_NAME}-query-cache")
        self.os_client = os_client
        self.prompt_registry = PromptRegistry()
        self.model_id = "anthropic.claude-3-5-sonnet-20240620-v1:0"

    def _get_cache_key(self, context: ResolvedQueryContext) -> str:
        """
        Generates a deterministic hash of the INTENT (Entities + Query Semantics).
        """
        stable_repr = {
            "entities": sorted([e['id'] for e in context.resolved_companies], key=lambda x: x),
            # In a full prod system, we might use a vector hash of the query. 
            # For now, we normalize string.
            "query_norm": context.expanded_query.lower().strip()
        }
        return hashlib.sha256(json.dumps(stable_repr).encode()).hexdigest()

    def _call_llm(self, system_prompt: str, user_prompt: str) -> str:
        """
        Wraps Bedrock invocation with basic error handling.
        """
        try:
            response = self.bedrock.converse(
                modelId=self.model_id,
                system=[{"text": system_prompt}],
                messages=[{"role": "user", "content": [{"text": user_prompt}]}],
                inferenceConfig={"temperature": 0.0} # Deterministic
            )
            return response['output']['message']['content'][0]['text']
        except Exception as e:
            logger.error(f"Bedrock invocation failed: {e}")
            raise e

    def _clean_json(self, raw_text: str) -> str:
        """Removes Markdown fences if present."""
        if "```json" in raw_text:
            return raw_text.split("```json")[1].split("```")[0]
        if "```" in raw_text:
            return raw_text.split("```")[1].split("```")[0]
        return raw_text

    def generate_verified_dsl(self, context: ResolvedQueryContext) -> Dict[str, Any]:
        """
        OPTIMIZATION: Semantic Cache + Self-Healing Loop.
        """
        # 1. Semantic Cache Lookup
        cache_key = self._get_cache_key(context)
        try:
            response = self.cache_table.get_item(Key={'pk': cache_key})
            if 'Item' in response:
                # Check TTL
                if response['Item'].get('ttl', 0) > time.time():
                    logger.info("Semantic Cache Hit: Serving DSL from DynamoDB")
                    return json.loads(response['Item']['dsl'])
        except Exception as e:
            logger.warning(f"Cache read failed: {e}")

        # 2. Fetch Prompt from Registry
        system_template = self.prompt_registry.get_prompt("DSL_GENERATION")
        
        # 3. Construct Prompts
        system_prompt = f"""
        {system_template}
        
        CURRENT DATE: {datetime.now().strftime("%Y-%m-%d")}
        
        SCHEMA RULES:
        1. Index: 'expert-graph-v2'
        2. 'roles' is NESTED. Use nested queries with 'inner_hits' (name='evidence') to retrieve matching bullets.
        3. 'roles.company_canonical.id' is a keyword.
        4. 'roles.description_bullets.embedding' is knn_vector (1024 dim).
        """
        
        user_prompt = f"""
        Query: "{context.expanded_query}"
        Entities: {json.dumps(context.resolved_companies)}
        """

        # 4. Self-Healing Generation Loop
        dsl = None
        last_error = None
        
        for attempt in range(3):
            try:
                # If retrying, append error context
                if last_error:
                    user_prompt += f"\n\nPREVIOUS ERROR: {last_error}\nFIX THE JSON SYNTAX."

                raw_resp = self._call_llm(system_prompt, user_prompt)
                dsl = json.loads(self._clean_json(raw_resp))

                # VALIDATION: Dry Run against OpenSearch
                self.os_client.indices.validate_query(
                    index="expert-graph-v2",
                    body=dsl,
                    explain=True
                )
                
                logger.info(f"DSL generated and verified on attempt {attempt+1}")
                break # Success

            except Exception as e:
                logger.warning(f"DSL Generation/Validation Failed (Attempt {attempt+1}): {e}")
                last_error = str(e)
                if attempt == 2:
                    raise ValueError(f"Failed to generate valid DSL after 3 attempts: {last_error}")

        # 5. Write to Cache
        try:
            self.cache_table.put_item(
                Item={
                    'pk': cache_key,
                    'dsl': json.dumps(dsl),
                    'ttl': int(time.time()) + 604800 # 7 Days
                }
            )
        except Exception as e:
            logger.warning(f"Cache write failed: {e}")

        return dsl

    def generate_relaxed_dsl(self, context: ResolvedQueryContext, failed_dsl: Dict) -> Dict[str, Any]:
        """
        OPTIMIZATION: Adaptive Relaxation.
        Asked when the strict query returns 0 results.
        """
        system_prompt = "You are a Search Logic Optimizer."
        user_prompt = f"""
        The previous DSL returned 0 results.
        Original Query: "{context.original_query}"
        Failed DSL: {json.dumps(failed_dsl)}
        
        TASK:
        1. Keep the core Role/Title intent.
        2. Convert strict 'must' filters on Company IDs to 'should' (boosted).
        3. Remove date range constraints if they are present.
        4. Return VALID JSON only.
        """
        
        raw_resp = self._call_llm(system_prompt, user_prompt)
        return json.loads(self._clean_json(raw_resp))