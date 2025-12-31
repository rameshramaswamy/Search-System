import boto3
import json
from typing import List, Dict
from pydantic import BaseModel
from backend.src.registry.client import RegistryClient
from backend.src.shared.utils import logger, AppConfig

class ResolvedQueryContext(BaseModel):
    original_query: str
    expanded_query: str # NEW: Synonyms added
    resolved_companies: List[Dict[str, str]] = []
    
class QueryResolver:
    def __init__(self):
        self.registry_client = RegistryClient(table_name=os.environ.get("REGISTRY_TABLE_NAME"))
        self.bedrock = boto3.client('bedrock-runtime', region_name=AppConfig.REGION)

    def expand_query(self, query: str) -> str:
        """
        OPTIMIZATION: Uses Haiku (Fast) to add synonyms.
        Input: "SaaS Sales Rep"
        Output: "SaaS Sales Rep OR Software as a Service Account Executive OR SDR"
        """
        prompt = f"""
        You are a Search Synonym Optimizer.
        Expand the following query with 2-3 technical synonyms or acronyms.
        Keep it concise. Join with OR.
        
        Query: {query}
        """
        try:
            # Bedrock Haiku call (Simplified for brevity)
            response = self.bedrock.converse(
                modelId="anthropic.claude-3-haiku-20240307-v1:0",
                messages=[{"role": "user", "content": [{"text": prompt}]}]
            )
            return response['output']['message']['content'][0]['text']
        except Exception:
            return query # Fail safe

    def resolve(self, user_query: str) -> ResolvedQueryContext:
        # 1. Expand (Parallelizable in real enterprise code)
        expanded = self.expand_query(user_query)
        
        # 2. Extract Entities (Using Registry O(1) Lookup)
        # (Re-using logic from Phase 2 Client)
        potential_entities = user_query.split()
        resolved_companies = []
        
        # Simple heuristic for prototype: Check every word
        # Enterprise: Use NER (Named Entity Recognition) model
        for word in potential_entities:
            cid = self.registry_client.lookup_alias("COMPANY", word)
            if cid:
                resolved_companies.append({"name": word, "id": cid})

        return ResolvedQueryContext(
            original_query=user_query,
            expanded_query=expanded,
            resolved_companies=resolved_companies
        )