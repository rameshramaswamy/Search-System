import boto3
import os
from cachetools import TTLCache, cached
from backend.src.shared.utils import logger, AppConfig

# Cache prompt for 5 minutes to reduce DB hits
prompt_cache = TTLCache(maxsize=10, ttl=300)

class PromptRegistry:
    def __init__(self):
        self.dynamodb = boto3.resource('dynamodb', region_name=AppConfig.REGION)
        self.table = self.dynamodb.Table(os.environ.get("REGISTRY_TABLE_NAME"))

    @cached(cache=prompt_cache)
    def get_prompt(self, prompt_name: str, version: str = "LATEST") -> str:
        """
        Fetches system prompt. Default fallback provided for safety.
        """
        try:
            # Schema: PK=PROMPT#<name>, SK=<version> (or 'ACTIVE')
            response = self.table.get_item(
                Key={'pk': f"PROMPT#{prompt_name}", 'sk': 'ACTIVE'}
            )
            if 'Item' in response:
                return response['Item']['template']
        except Exception as e:
            logger.error(f"Failed to fetch prompt {prompt_name}: {e}")
        
        # Fallback Hardcoded (Safety Net)
        return self._get_fallback_prompt(prompt_name)

    def _get_fallback_prompt(self, name):
        if name == "DSL_GENERATION":
            return """You are a Search Engineer. Generate OpenSearch DSL..."""
        return ""