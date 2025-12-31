import pytest
import json
import os
from backend.src.extraction.service import BedrockExtractor

# Load Golden Set (Profiles with known truth)
GOLDEN_SET_DIR = "../golden_set_data"

def load_golden_files():
    files = []
    for f in os.listdir(GOLDEN_SET_DIR):
        if f.endswith(".txt"):
            base = f[:-4]
            with open(f"{GOLDEN_SET_DIR}/{f}", "r") as txt:
                raw = txt.read()
            with open(f"{GOLDEN_SET_DIR}/{base}.json", "r") as j:
                expected = json.load(j)
            files.append((raw, expected))
    return files

@pytest.mark.integration
def test_extraction_accuracy():
    """
    Ensures Bedrock extraction matches Golden Set Schema.
    """
    extractor = BedrockExtractor()
    test_cases = load_golden_files()
    
    assert len(test_cases) > 0, "No Golden Set data found!"

    for raw_text, expected_json in test_cases:
        # Act
        result = extractor.extract(raw_text)
        
        # Assertions
        assert "roles" in result, "Schema Violation: Missing roles"
        assert len(result['roles']) == len(expected_json['roles']), f"Role Count Mismatch for {result.get('full_name')}"
        
        # Check strictness
        for role in result['roles']:
            assert role.get('company_raw'), "Schema Violation: Missing company"
            assert role.get('title_raw'), "Schema Violation: Missing title"
            
    print("✅ Prompt Validation Passed against Golden Set")

if __name__ == "__main__":
    # Can be run manually or via CI/CD
    pytest.main(["-v", "validate_prompt.py"])