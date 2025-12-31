import unittest
from backend.src.enrichment.date_utils import normalize_date
from backend.src.enrichment.resolver import EntityResolver

# Mock Registry Client
class MockRegistry:
    def get_registry_map(self, type):
        return {"amazon web services": "CMP-AWS", "uber": "CMP-UBER"}

class TestEnrichment(unittest.TestCase):
    
    def test_date_normalization(self):
        self.assertEqual(normalize_date("Summer 2020"), "2020-06-01")
        self.assertEqual(normalize_date("2020-01"), "2020-01-01")
        self.assertIsNone(normalize_date("Present"))

    def test_fuzzy_resolution(self):
        resolver = EntityResolver(MockRegistry())
        
        # Exact match (case insensitive)
        res = resolver.resolve_company("Uber")
        self.assertEqual(res['id'], "CMP-UBER")
        
        # Fuzzy match
        res = resolver.resolve_company("Amzn Web Svcs")
        self.assertEqual(res['id'], "CMP-AWS")
        self.assertTrue(res['confidence'] > 80)
        
        # No match
        res = resolver.resolve_company("Bakery Local 123")
        self.assertEqual(res['id'], "UNKNOWN")

if __name__ == '__main__':
    unittest.main()