import boto3
import json
import concurrent.futures
from typing import List, Dict
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from botocore.exceptions import ClientError
from backend.src.shared.utils import logger, AppConfig

class EvidenceChunker:
    def __init__(self):
        self.bedrock = boto3.client('bedrock-runtime', region_name=AppConfig.REGION)
        self.model_id = "amazon.titan-embed-text-v2:0" 

    def is_significant(self, text: str) -> bool:
        """
        OPTIMIZATION: filtering heuristic.
        Discard text that is unlikely to contain 'Investor Grade' signals.
        """
        # 1. Too short
        if len(text.split()) < 4:
            return False
            
        # 2. Stop-phrase filtering (Generic corporate speak)
        fluff_phrases = [
            "attended meetings", "coordinated with team", "responsible for duties",
            "worked independently", "references available", "team player"
        ]
        text_lower = text.lower()
        if any(p in text_lower for p in fluff_phrases):
            return False

        # 3. Digit Heuristic (Investors love numbers: "$5M", "30%", "2024")
        # If no numbers and very short, likely weak evidence.
        has_digit = any(char.isdigit() for char in text)
        if not has_digit and len(text.split()) < 7:
             return False

        return True
    
    @retry(
        retry=retry_if_exception_type(ClientError),
        stop=stop_after_attempt(5),
        wait=wait_exponential(min=1, max=10)
    )
    def embed_text(self, text: str) -> List[float]:
        """
        Generates 1024-dim vector. Retries on Throttling.
        """
        if not text or len(text.strip()) < 5:
            return [0.0] * 1024

        body = json.dumps({"inputText": text, "dimensions": 1024, "normalize": True})
        
        response = self.bedrock.invoke_model(
            modelId=self.model_id,
            body=body,
            accept="application/json",
            contentType="application/json"
        )
        response_body = json.loads(response.get('body').read())
        return response_body['embedding']

    def process_profile(self, profile: Dict) -> Dict:
        """
        OPTIMIZATION: Parallel execution for embeddings.
        """
        logger.info(f"Chunking profile for {profile.get('full_name')}")
        
        if 'roles' not in profile:
            return profile

        # Flatten all bullets to process in a single batch-like parallel executor
        tasks = []
        for role in profile['roles']:
            for bullet in role.get('description_bullets', []):
                if isinstance(bullet, str) and  self.is_significant(bullet): # Verify it's not already processed
                    tasks.append((role, bullet))
                else:
                    pass
                 

        if not tasks:
            return profile

        # Use ThreadPool to hit Bedrock API concurrently (I/O Bound)
        # Max workers = 10 to respect default account quotas gracefully
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            # Create a map of {future: (role_obj, original_text)}
            future_to_bullet = {
                executor.submit(self.embed_text, text): (role, text)
                for role, text in tasks
            }
            
            # Temporary storage to rebuild structure
            # We can't modify the 'role' object safely in threads without locks, 
            # so we gather results first.
            results = {} # { id(role): [ {text, embedding} ] }

            for future in concurrent.futures.as_completed(future_to_bullet):
                role, text = future_to_bullet[future]
                try:
                    embedding = future.result()
                    role_id = id(role)
                    if role_id not in results:
                        results[role_id] = []
                    results[role_id].append({"text": text, "embedding": embedding})
                except Exception as e:
                    logger.error(f"Failed to embed bullet: {text[:20]}... Error: {e}")

        # Re-assemble the profile
        for role in profile['roles']:
            if id(role) in results:
                role['description_bullets'] = results[id(role)]
            else:
                role['description_bullets'] = [] # Clear if no valid bullets

        return profile