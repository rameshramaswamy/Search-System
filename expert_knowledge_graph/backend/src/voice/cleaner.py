import boto3
from backend.src.shared.utils import logger, AppConfig

class TranscriptCleaner:
    def __init__(self):
        self.bedrock = boto3.client('bedrock-runtime', region_name=AppConfig.REGION)
        self.model_id = "anthropic.claude-3-haiku-20240307-v1:0"

    def clean(self, raw_text: str, domain_context: str = "General Finance") -> str:
        """
        OPTIMIZATION: Injects domain context to disambiguate acronyms.
        """
        if not raw_text: return ""

        system_prompt = f"""
        Role: Voice Query Corrector.
        User Context: {domain_context}.
        Input: Raw ASR transcript.
        Output: Corrected Search Query ONLY.
        
        Rules:
        1. Fix domain-specific acronyms based on User Context.
           (e.g. if Medical, 'stat' -> 'STAT'. If Tech, 'stat' -> 'Statistics').
        2. Fix 'sas'->'SaaS', 'ebit da'->'EBITDA'.
        3. Remove filler words.
        """

        try:
            response = self.bedrock.converse(
                modelId=self.model_id,
                system=[{"text": system_prompt}],
                messages=[{"role": "user", "content": [{"text": raw_text}]}],
                inferenceConfig={"temperature": 0.0, "maxTokens": 100}
            )
            return response['output']['message']['content'][0]['text'].strip()
        except Exception:
            return raw_text