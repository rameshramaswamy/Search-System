from rapidfuzz import process, fuzz, utils
from backend.src.registry.client import RegistryClient
from typing import Dict, Any

class ResolutionResult:
    def __init__(self, id: str, name: str, method: str, score: float):
        self.id = id
        self.name = name
        self.method = method # 'EXACT', 'ALIAS', 'FUZZY', 'UNKNOWN'
        self.score = score

    def to_dict(self):
        return self.__dict__

class EntityResolver:
    def __init__(self, registry_client: RegistryClient):
        self.registry = registry_client
        # Pre-load maps into memory (cached by client)
        self.company_map = self.registry.get_alias_map("COMPANY")
        # Reverse map for display names (ID -> Name)
        # In prod, this would be optimized, here we hack it for brevity
        self.id_to_name = {v['canonical_id']: v['display_name'] for v in self.registry.get_all_entities("COMPANY")}

    def resolve_company(self, raw_text: str) -> Dict[str, Any]:
        if not raw_text:
            return ResolutionResult("UNKNOWN", "None", "EMPTY", 0).to_dict()

        normalized_text = utils.default_process(raw_text) # lowercase, trim, remove accents
        
        # 1. Exact / Alias Match (Fastest)
        if normalized_text in self.company_map:
            cid = self.company_map[normalized_text]
            return ResolutionResult(
                id=cid, 
                name=self.id_to_name.get(cid, raw_text), 
                method="EXACT_ALIAS", 
                score=100.0
            ).to_dict()

        # 2. Fuzzy Match (Slower)
        # We match against the KEYS of the map (which includes aliases)
        choices = list(self.company_map.keys())
        match = process.extractOne(
            normalized_text, 
            choices, 
            scorer=fuzz.token_sort_ratio,
            score_cutoff=85 # Strict threshold for Investor Grade
        )

        if match:
            matched_alias, score, _ = match
            cid = self.company_map[matched_alias]
            return ResolutionResult(
                id=cid, 
                name=self.id_to_name.get(cid, raw_text), 
                method="FUZZY", 
                score=float(score)
            ).to_dict()

        return ResolutionResult("UNKNOWN", raw_text, "FAILED", 0).to_dict()