import sys
import os

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.src.evaluation.runner import RegressionRunner

if __name__ == "__main__":
    # Path to the curated set of PDFs/JSONs
    GOLDEN_SET_DIR = "tests/golden_set_data"
    
    runner = RegressionRunner(GOLDEN_SET_DIR)
    success = runner.run_suite()
    
    if success:
        sys.exit(0)
    else:
        sys.exit(1) # Non-zero exit code stops the deployment pipeline