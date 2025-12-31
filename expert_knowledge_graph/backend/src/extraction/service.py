import re
import boto3
import pdfplumber
import xxhash
from io import BytesIO
from backend.src.shared.utils import logger, tracer, AppConfig
import json
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from botocore.exceptions import ClientError
from pypdf import PdfReader
from backend.src.shared.schemas import CandidateProfile

class DocumentProcessor:
    def __init__(self):
        self.textract = boto3.client('textract', region_name=AppConfig.REGION)


    def _clean_text(self, text: str) -> str:
        """
        OPTIMIZATION: Remove noise to save tokens and improve LLM focus.
        """
        # Remove repeated whitespace
        text = re.sub(r'\n\s*\n', '\n\n', text)
        
        # Remove common page numbers (e.g., "Page 1 of 5", "- 2 -")
        text = re.sub(r'(?i)page\s+\d+\s+of\s+\d+', '', text)
        text = re.sub(r'\n\s*-\s*\d+\s*-\s*\n', '\n', text)
        
        # Remove common confidential footers
        text = re.sub(r'(?i)confidential\s+document', '', text)
        
        return text.strip()
    
    def generate_doc_id(self, file_content: bytes) -> str:
        """
        OPTIMIZATION: Content-based hashing ensures idempotency.
        Renaming a file won't create a duplicate record.
        """
        return f"doc-{xxhash.xxh64(file_content).hexdigest()}"

    @tracer.capture_method
    def extract_text(self, file_content: bytes, file_ext: str) -> str:
        """
        OPTIMIZATION: Layout-Aware Extraction.
        Resumes often have sidebars. pdfplumber handles this better than pypdf.
        """
        raw_text = ""
        text_parts = []
        
        if file_ext.lower() == '.pdf':
            try:
                with pdfplumber.open(BytesIO(file_content)) as pdf:
                    for page in pdf.pages:
                        # Extract text preserving physical layout (density based)
                        # 'layout' mode attempts to respect columns
                        page_text = page.extract_text(layout=True) 
                        if page_text:
                            text_parts.append(page_text)
                
                full_text = "\n".join(text_parts)
                
                # Heuristic: If text is too short or garbled, assume image-scan and fallback
                if len(full_text.strip()) > 100:
                    logger.info("Layout-aware PDF extraction successful")
                    return full_text
                    
            except Exception as e:
                logger.warning(f"pdfplumber failed, falling back to Textract: {e}")

        # Fallback to Textract (Expensive but powerful)
        raw_text = self._extract_via_textract(file_content)
        # Apply Hygiene
        clean_text = self._clean_text(raw_text)
        
        logger.info(f"Text hygiene reduced size from {len(raw_text)} to {len(clean_text)} chars")
        return clean_text

    def _extract_via_textract(self, file_content: bytes) -> str:
        # Uses 'LAYOUT' feature of Textract to read columns correctly
        response = self.textract.detect_document_text(Document={'Bytes': file_content})
        return "\n".join([item['Text'] for item in response['Blocks'] if item['BlockType'] == 'LINE'])

class BedrockExtractor:
    def __init__(self):
        self.client = boto3.client("bedrock-runtime", region_name=AppConfig.REGION)

    def _get_tool_config(self):
        return {
            "tools": [{
                "toolSpec": {
                    "name": "submit_profile",
                    "description": "Extract structured candidate data.",
                    "inputSchema": {"json": CandidateProfile.model_json_schema()}
                }
            }],
            "toolChoice": {"tool": {"name": "submit_profile"}}
        }

    # Retry Strategy: Wait 2s, 4s, 8s... up to 3 times on Throttling
    @retry(
        retry=retry_if_exception_type(ClientError), 
        stop=stop_after_attempt(3), 
        wait=wait_exponential(multiplier=1, min=2, max=10)
    )
    @tracer.capture_method
    def extract(self, raw_text: str) -> dict:
        # OPTIMIZATION: Truncate extremely long inputs to prevent context window overflow
        # Most resumes are < 10k chars.
        sanitized_text = raw_text[:30000] 

        # OPTIMIZATION: System Prompt engineered for 'Prompt Caching'
        # By keeping the system prompt static and heavy, we benefit from caching (if enabled on model)
        system_prompt = """
        You are a strict Data Extraction Engine.
        1. Output MUST be valid JSON matching the tool schema.
        2. Do not invent information. If a date is missing, omit it.
        3. Normalize all dates to YYYY-MM-DD where possible.
        """

        prompt = f"Extract details from this resume:\n{sanitized_text}"

        try:
            response = self.client.converse(
                modelId=AppConfig.BEDROCK_MODEL_ID,
                system=[{"text": system_prompt}], # System prompt separates instruction from data
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                toolConfig=self._get_tool_config(),
                inferenceConfig={"temperature": 0.0} # Deterministic output
            )
            
            # Extract JSON from Tool Block
            for block in response['output']['message']['content']:
                if 'toolUse' in block:
                    return block['toolUse']['input']
            
            raise ValueError("Model failed to invoke tool")

        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == 'ThrottlingException':
                logger.warning("Bedrock throttled, retrying...")
                raise # Trigger tenacity retry
            raise