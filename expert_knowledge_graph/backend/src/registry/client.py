import boto3
import time
from cachetools import TTLCache, cached
from typing import Dict, List, Optional, Any
from backend.src.shared.utils import logger, AppConfig
hot_alias_cache = TTLCache(maxsize=1000, ttl=300)
# Cache up to 10,000 items for 10 minutes
registry_cache = TTLCache(maxsize=10000, ttl=600)

class RegistryClient:
    def __init__(self, table_name: str):
        self.dynamodb = boto3.resource('dynamodb', region_name=AppConfig.REGION)
        self.table = self.dynamodb.Table(table_name)

    @cached(cache=hot_alias_cache)
    def lookup_alias(self, registry_type: str, raw_text: str) -> Optional[str]:
        """
        OPTIMIZATION: O(1) Direct Lookup. No scanning.
        Returns canonical_id if found, else None.
        """
        try:
            # Construct the deterministic PK
            pk = f"ALIAS#{registry_type}#{raw_text.lower().strip()}"
            
            response = self.table.get_item(
                Key={'pk': pk, 'sk': 'LOOKUP'}
            )
            
            if 'Item' in response:
                return response['Item']['canonical_id']
            return None
        except Exception as e:
            logger.error(f"DynamoDB Lookup Error: {e}")
            return None

    @cached(cache=registry_cache)
    def get_all_entities(self, registry_type: str) -> List[Dict[str, Any]]:
        """
        Fetches all entities of a type. 
        OPTIMIZATION: In Enterprise, this might be too large. 
        We use 'Scan' here assuming <50k entities. For >1M, use OpenSearch or S3 exports.
        """
        try:
            # Query PK only
            response = self.table.query(
                KeyConditionExpression=boto3.dynamodb.conditions.Key('pk').eq(f"REGISTRY#{registry_type}")
            )
            return response.get('Items', [])
        except Exception as e:
            logger.error(f"Registry fetch failed: {e}")
            return []

    def get_alias_map(self, registry_type: str) -> Dict[str, str]:
        """
        Constructs a reverse lookup map: { "aws": "CMP-1002", "amazon": "CMP-1002" }
        Includes the primary name AND all aliases.
        """
        entities = self.get_all_entities(registry_type)
        lookup_map = {}
        
        for item in entities:
            canonical_id = item['canonical_id']
            # Map Primary Name
            lookup_map[item['sk']] = canonical_id
            
            # Map Aliases
            if 'aliases' in item and isinstance(item['aliases'], list):
                for alias in item['aliases']:
                    lookup_map[alias.lower()] = canonical_id
                    
        return lookup_map
    
    def get_canonical_info(self, canonical_id: str) -> Dict:
        """Helper to get pretty name after resolution"""
        # In a real app, this would be a BatchGetItem or separate cache
        # For prototype, we assume the caller has the ID and Name from the resolution step
        pass

    def batch_lookup_aliases(self, registry_type: str, raw_names: List[str]) -> Dict[str, str]:
        """
        OPTIMIZATION: Fetches up to 100 aliases in a single HTTP request.
        Input: ["AWS", "Amazon", "AWS"]
        Output: { "aws": "CMP-1002", "amazon": "CMP-1002" }
        """
        if not raw_names:
            return {}

        # 1. Deduplicate and normalize keys
        unique_keys = list(set(n.lower().strip() for n in raw_names if n))
        
        # DynamoDB BatchGetItem limit is 100. Chunk if necessary (rare for resumes)
        # For simplicity, taking first 100. In prod, use a chunking utility.
        batch_keys = unique_keys[:100]
        
        keys_to_fetch = [
            {'pk': f"ALIAS#{registry_type}#{k}", 'sk': 'LOOKUP'} 
            for k in batch_keys
        ]

        if not keys_to_fetch:
            return {}

        try:
            response = self.dynamodb.batch_get_item(
                RequestItems={
                    self.table.name: {
                        'Keys': keys_to_fetch,
                        'ProjectionExpression': 'pk, canonical_id' # Fetch only what we need
                    }
                }
            )
            
            # Map back: { "normalized_input": "canonical_id" }
            result_map = {}
            for item in response['Responses'].get(self.table.name, []):
                # pk is "ALIAS#COMPANY#aws", extract "aws"
                original_alias = item['pk'].split('#')[-1]
                result_map[original_alias] = item['canonical_id']
                
            return result_map

        except Exception as e:
            logger.error(f"Batch lookup failed: {e}")
            return {}