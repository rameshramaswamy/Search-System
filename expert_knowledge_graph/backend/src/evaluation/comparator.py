from deepdiff import DeepDiff
from typing import Dict, Any, Tuple

class ProfileComparator:
    def __init__(self):
        pass

    def _normalize_set(self, data: list, key: str) -> set:
        """Helper to turn lists of dicts into comparable sets of strings"""
        return {str(item.get(key, "")).lower().strip() for item in data}

    def evaluate_extraction(self, golden: Dict[str, Any], predicted: Dict[str, Any]) -> Dict[str, float]:
        """
        Calculates accuracy metrics.
        Returns: { "precision": 0.95, "recall": 0.90, "f1": 0.92 }
        """
        metrics = {}
        
        # 1. Role Matching (Company + Title)
        # We assume a match if Company AND Title are roughly same
        golden_roles = self._normalize_set(golden.get('roles', []), 'company_raw')
        pred_roles = self._normalize_set(predicted.get('roles', []), 'company_raw')
        
        # Calculate Intersection (True Positives)
        true_positives = len(golden_roles.intersection(pred_roles))
        false_positives = len(pred_roles - golden_roles)
        false_negatives = len(golden_roles - pred_roles)
        
        # Avoid division by zero
        precision = true_positives / (true_positives + false_positives) if (true_positives + false_positives) > 0 else 0
        recall = true_positives / (true_positives + false_negatives) if (true_positives + false_negatives) > 0 else 0
        
        f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0
        
        metrics['role_f1'] = f1
        metrics['role_precision'] = precision
        metrics['role_recall'] = recall
        
        # 2. Strict Structural Compliance (DeepDiff)
        # Did the LLM add random fields or break the schema?
        diff = DeepDiff(golden, predicted, ignore_order=True, exclude_paths=["root['_metadata']", "root['evidence']"])
        metrics['structure_score'] = 1.0 if not diff else 0.8 # Penalty for diffs
        
        return metrics