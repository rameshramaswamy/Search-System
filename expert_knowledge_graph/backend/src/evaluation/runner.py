import json
import os
import glob
from concurrent.futures import ThreadPoolExecutor
from backend.src.extraction.service import BedrockExtractor
from backend.src.evaluation.comparator import ProfileComparator
from backend.src.shared.utils import logger

class RegressionRunner:
    def __init__(self, golden_set_path: str):
        self.golden_path = golden_set_path
        self.extractor = BedrockExtractor() # Uses the current Prod Prompt
        self.comparator = ProfileComparator()

    def run_single_case(self, txt_file: str) -> dict:
        """Runs extraction on one resume and compares to truth."""
        base_name = os.path.splitext(txt_file)[0]
        json_file = f"{base_name}.json"
        
        if not os.path.exists(json_file):
            logger.warning(f"Missing Golden JSON for {txt_file}")
            return None

        # Load Data
        with open(txt_file, 'r') as f: raw_text = f.read()
        with open(json_file, 'r') as f: golden_json = json.load(f)

        # Execute LLM (The System Under Test)
        try:
            predicted_json = self.extractor.extract(raw_text)
        except Exception as e:
            logger.error(f"Extraction failed for {txt_file}: {e}")
            return {"file": txt_file, "error": str(e), "score": 0}

        # Compare
        scores = self.comparator.evaluate_extraction(golden_json, predicted_json)
        scores['file'] = os.path.basename(txt_file)
        return scores

    def run_suite(self) -> bool:
        """
        Executes full regression suite.
        Returns: True if PASS (Avg F1 > 0.95), False otherwise.
        """
        txt_files = glob.glob(os.path.join(self.golden_path, "*.txt"))
        results = []

        print(f"🚀 Starting Regression Test on {len(txt_files)} cases...")
        
        # Run in parallel to save time
        with ThreadPoolExecutor(max_workers=5) as executor:
            for res in executor.map(self.run_single_case, txt_files):
                if res: results.append(res)

        # Aggregate Results
        avg_f1 = sum(r.get('role_f1', 0) for r in results) / len(results)
        
        print("\n=== Regression Results ===")
        print(f"Average Role F1 Score: {avg_f1:.4f}")
        
        for res in results:
            status = "✅" if res.get('role_f1', 0) > 0.9 else "❌"
            print(f"{status} {res['file']}: F1={res.get('role_f1', 0):.2f}")

        # Quality Gate
        THRESHOLD = 0.95
        if avg_f1 >= THRESHOLD:
            print(f"PASS: System meets quality standards (> {THRESHOLD})")
            return True
        else:
            print(f"FAIL: Regression detected. Average F1 {avg_f1:.4f} < {THRESHOLD}")
            return False